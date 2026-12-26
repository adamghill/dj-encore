//! dj-encore's Rust engine.
//!
//! Two entry points. `encode` (src/narrow.rs, docs/adr/0011) encodes whole payloads made of
//! exact builtins and Django's types, or gives up before any user code runs so stock can encode
//! the call. Everything else goes through CPython's C encoder (`_json.c`), which calls
//! `default(o)` for every value it doesn't know, and `default` here is that `default`. Exact `datetime`, `date`, `time`,
//! `timedelta`, `Decimal` and `UUID` are formatted here, from their fields. Anything else
//! (subclasses, other tzinfos, aware times, lazy strings, unknown types, a type switched off in
//! `TYPES`) goes to Django's own `default`, exactly as stock: same call, same arguments,
//! same exceptions. See docs/plan.md ("Phases", "`DjangoJSONEncoder.default`").

use std::os::raw::c_int;
use std::sync::atomic::{AtomicU32, AtomicU64, Ordering::Relaxed};

use pyo3::exceptions::PyRuntimeError;
use pyo3::ffi;
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;

mod narrow;

// TYPES bits: which types this formats itself (dj_encore/conf.py keeps the same list)
const DATETIME: u32 = 1;
const DATE: u32 = 2;
const TIME: u32 = 4;
const TIMEDELTA: u32 = 8;
const DECIMAL: u32 = 16;
const UUID: u32 = 32;
// Not a type: Django 6.2's rule for datetimes and times (#37108), 1-999 µs written with no
// fraction instead of `.000`. Set when the startup probe finds this Django's default follows it.
const SUB_MS_NO_FRACTION: u32 = 64;

static MASK: AtomicU32 = AtomicU32::new(0);
// Counters for tests (docs/conventions.md, "Check that the fast path ran")
static DEFAULT_RUST: AtomicU64 = AtomicU64::new(0);
static DEFAULT_STOCK: AtomicU64 = AtomicU64::new(0);
static ENCODED: AtomicU64 = AtomicU64::new(0);
static GAVE_UP: AtomicU64 = AtomicU64::new(0);

/// What `init` was given: Django's `default`, this module's `default` (to recognize it in
/// `self.default`) and the exact types checked by pointer.
pub(crate) struct State {
    stock_default: Py<PyAny>,
    default: Py<PyAny>,
    timezone: Py<PyAny>,
    zoneinfo: Py<PyAny>,
    decimal: Py<PyAny>,
    uuid: Py<PyAny>,
    method: Py<PyAny>,
}

static STATE: PyOnceLock<State> = PyOnceLock::new();

extern "C" {
    // CPython's instancemethod (Include/cpython/classobject.h): binds a builtin to the instance
    // like a Python function does, so `self.default` is a bound method with no Python frame.
    fn PyInstanceMethod_New(func: *mut ffi::PyObject) -> *mut ffi::PyObject;
    // Bound methods (Include/cpython/classobject.h), not wrapped by pyo3-ffi. Their type is in
    // `State`: Windows can't link the `PyMethod_Type` static from outside pyo3-ffi. Both
    // functions link there only because of .cargo/config.toml.
    fn PyMethod_Function(method: *mut ffi::PyObject) -> *mut ffi::PyObject;
}

/// Small ASCII writer on the stack: every formatted value is ASCII and at most ~40 bytes.
struct Buf {
    data: [u8; 48],
    len: usize,
}

/// "00" to "99", for writing two digits at a time.
const PAIRS: &[u8; 200] = b"\
0001020304050607080910111213141516171819\
2021222324252627282930313233343536373839\
4041424344454647484950515253545556575859\
6061626364656667686970717273747576777879\
8081828384858687888990919293949596979899";

impl Buf {
    fn new() -> Self {
        // Never read past `len`; zeroing 48 bytes is cheaper than reasoning about MaybeUninit
        Buf {
            data: [0; 48],
            len: 0,
        }
    }

    #[inline]
    fn byte(&mut self, b: u8) {
        self.data[self.len] = b;
        self.len += 1;
    }

    #[inline]
    fn bytes(&mut self, s: &[u8]) {
        self.data[self.len..self.len + s.len()].copy_from_slice(s);
        self.len += s.len();
    }

    /// `n` (< 100) as two digits, `%02d`.
    #[inline]
    fn two(&mut self, n: u64) {
        let i = (n as usize) * 2;
        self.bytes(&PAIRS[i..i + 2]);
    }

    /// `n` zero-padded to `width` digits (wider if `n` needs it), like `%0*d`.
    #[inline]
    fn padded(&mut self, mut n: u64, width: usize) {
        if width == 2 && n < 100 {
            return self.two(n);
        }
        if width == 4 && n < 10_000 {
            self.two(n / 100);
            return self.two(n % 100);
        }
        let mut digits = [b'0'; 20];
        let mut i = digits.len();
        while n > 0 {
            i -= 1;
            digits[i] = b'0' + (n % 10) as u8;
            n /= 10;
        }
        let start = (digits.len() - width).min(i);
        self.bytes(&digits[start..]);
    }

    /// A new `str` from the buffer, written in place as a compact ASCII string.
    fn to_str<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        unsafe {
            let s = ffi::PyUnicode_New(self.len as ffi::Py_ssize_t, 127);
            if s.is_null() {
                return Err(PyErr::fetch(py));
            }
            std::ptr::copy_nonoverlapping(
                self.data.as_ptr(),
                ffi::PyUnicode_DATA(s) as *mut u8,
                self.len,
            );
            Ok(Bound::from_owned_ptr(py, s))
        }
    }
}

/// `YYYY-MM-DD`, as `date.isoformat()`.
fn write_date(buf: &mut Buf, year: c_int, month: c_int, day: c_int) {
    buf.padded(year as u64, 4);
    buf.byte(b'-');
    buf.padded(month as u64, 2);
    buf.byte(b'-');
    buf.padded(day as u64, 2);
}

/// `HH:MM:SS`, then `.mmm`. Django 5.2-6.1 cut `isoformat()` to milliseconds (`r[:23] + r[26:]`
/// for datetimes, `r[:12]` for times), so any microseconds give `.mmm`, `.000` included; 6.2
/// asks for `timespec="milliseconds"` only when there is a whole millisecond
/// (`sub_ms_no_fraction`).
fn write_time(
    buf: &mut Buf,
    hour: c_int,
    minute: c_int,
    second: c_int,
    micro: c_int,
    sub_ms_no_fraction: bool,
) {
    buf.padded(hour as u64, 2);
    buf.byte(b':');
    buf.padded(minute as u64, 2);
    buf.byte(b':');
    buf.padded(second as u64, 2);
    if micro >= 1000 || (micro != 0 && !sub_ms_no_fraction) {
        buf.byte(b'.');
        buf.padded((micro / 1000) as u64, 3);
    }
}

/// A timedelta's total microseconds (exact: days alone can exceed i64 microseconds' range).
unsafe fn delta_micros(d: *mut ffi::PyObject) -> i128 {
    let days = ffi::PyDateTime_DELTA_GET_DAYS(d) as i128;
    let seconds = ffi::PyDateTime_DELTA_GET_SECONDS(d) as i128;
    let micros = ffi::PyDateTime_DELTA_GET_MICROSECONDS(d) as i128;
    (days * 86_400 + seconds) * 1_000_000 + micros
}

/// The UTC offset as `isoformat()` writes it (`±HH:MM[:SS[.ffffff]]`), with Django's `+00:00`
/// → `Z`. False if the offset isn't one `isoformat()` would accept (it would raise; stock
/// formats it instead, raising the same way).
fn write_offset(buf: &mut Buf, total: i128) -> bool {
    const DAY: i128 = 86_400_000_000;
    if total <= -DAY || total >= DAY {
        return false;
    }
    if total == 0 {
        buf.byte(b'Z');
        return true;
    }
    buf.byte(if total < 0 { b'-' } else { b'+' });
    let total = total.unsigned_abs() as u64;
    let micros = total % 1_000_000;
    let seconds = total / 1_000_000;
    buf.padded(seconds / 3600, 2);
    buf.byte(b':');
    buf.padded(seconds / 60 % 60, 2);
    let rest = seconds % 60;
    if rest != 0 || micros != 0 {
        buf.byte(b':');
        buf.padded(rest, 2);
        if micros != 0 {
            buf.byte(b'.');
            buf.padded(micros, 6);
        }
    }
    true
}

/// Django's `default` for an exact datetime, or None to hand it to stock.
fn datetime<'py>(
    py: Python<'py>,
    state: &State,
    o: &Bound<'py, PyAny>,
    sub_ms_no_fraction: bool,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let p = o.as_ptr();
    let mut buf = Buf::new();
    unsafe {
        write_date(
            &mut buf,
            ffi::PyDateTime_GET_YEAR(p),
            ffi::PyDateTime_GET_MONTH(p),
            ffi::PyDateTime_GET_DAY(p),
        );
        buf.byte(b'T');
        write_time(
            &mut buf,
            ffi::PyDateTime_DATE_GET_HOUR(p),
            ffi::PyDateTime_DATE_GET_MINUTE(p),
            ffi::PyDateTime_DATE_GET_SECOND(p),
            ffi::PyDateTime_DATE_GET_MICROSECOND(p),
            sub_ms_no_fraction,
        );
        let tz = ffi::PyDateTime_DATE_GET_TZINFO(p);
        if tz == ffi::PyDateTime_TimeZone_UTC() {
            // datetime.timezone.utc, what Django's database backends attach: its utcoffset() is
            // CPython's C code returning a constant zero, so not calling it can't be observed
            buf.byte(b'Z');
        } else if tz != ffi::Py_None() {
            // Only tzinfos whose utcoffset() is CPython's own: no user code to run differently
            let tz_type = ffi::Py_TYPE(tz) as *mut ffi::PyObject;
            if tz_type != state.timezone.as_ptr() && tz_type != state.zoneinfo.as_ptr() {
                return Ok(None);
            }
            // One utcoffset() call, as isoformat() makes
            let tz = Bound::from_borrowed_ptr(py, tz);
            let offset = tz.call_method1(pyo3::intern!(py, "utcoffset"), (o,))?;
            if !offset.is_none() {
                if ffi::PyDelta_CheckExact(offset.as_ptr()) == 0 {
                    return Ok(None);
                }
                if !write_offset(&mut buf, delta_micros(offset.as_ptr())) {
                    return Ok(None);
                }
            }
        }
    }
    buf.to_str(py).map(Some)
}

/// Django's `duration_iso_string`: `[-]P{days}DT{HH}H{MM}M{SS}[.ffffff]S` of the absolute value.
fn timedelta<'py>(py: Python<'py>, o: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
    let total = unsafe { delta_micros(o.as_ptr()) };
    let abs = total.unsigned_abs();
    let days = abs / 86_400_000_000;
    if days > 999_999_999 {
        // Unreachable: |timedelta.min| is exactly 999,999,999 days. A guard in case a CPython
        // ever widens the range: Django's own `default` then decides
        return Ok(None);
    }
    let mut buf = Buf::new();
    if total < 0 {
        buf.byte(b'-');
    }
    let micros = (abs % 1_000_000) as u64;
    let seconds = (abs / 1_000_000 % 86_400) as u64;
    buf.byte(b'P');
    buf.padded(days as u64, 1);
    buf.bytes(b"DT");
    buf.padded(seconds / 3600, 2);
    buf.byte(b'H');
    buf.padded(seconds / 60 % 60, 2);
    buf.byte(b'M');
    buf.padded(seconds % 60, 2);
    if micros != 0 {
        buf.byte(b'.');
        buf.padded(micros, 6);
    }
    buf.byte(b'S');
    buf.to_str(py).map(Some)
}

/// `str(uuid)`: 8-4-4-4-12 lowercase hex of its `int`.
fn uuid<'py>(py: Python<'py>, o: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
    let Ok(value) = o.getattr(pyo3::intern!(py, "int"))?.extract::<u128>() else {
        return Ok(None); // not what UUID() makes: stock's '%032x' decides
    };
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut buf = Buf::new();
    for i in 0..32 {
        if matches!(i, 8 | 12 | 16 | 20) {
            buf.byte(b'-');
        }
        buf.byte(HEX[((value >> (124 - 4 * i)) & 0xf) as usize]);
    }
    buf.to_str(py).map(Some)
}

/// `o` formatted as Django's `default` would, or None when stock's `default` must run.
pub(crate) fn format_type<'py>(
    py: Python<'py>,
    state: &State,
    o: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let mask = MASK.load(Relaxed);
    let p = o.as_ptr();
    let tp = unsafe { ffi::Py_TYPE(p) } as *mut ffi::PyObject;
    unsafe {
        if ffi::PyDateTime_CheckExact(p) != 0 {
            if mask & DATETIME != 0 {
                return datetime(py, state, o, mask & SUB_MS_NO_FRACTION != 0);
            }
        } else if ffi::PyDate_CheckExact(p) != 0 {
            if mask & DATE != 0 {
                let mut buf = Buf::new();
                write_date(
                    &mut buf,
                    ffi::PyDateTime_GET_YEAR(p),
                    ffi::PyDateTime_GET_MONTH(p),
                    ffi::PyDateTime_GET_DAY(p),
                );
                return buf.to_str(py).map(Some);
            }
        } else if ffi::PyTime_CheckExact(p) != 0 {
            // An aware time raises in stock; any tzinfo at all goes there
            if mask & TIME != 0 && ffi::PyDateTime_TIME_GET_TZINFO(p) == ffi::Py_None() {
                let mut buf = Buf::new();
                write_time(
                    &mut buf,
                    ffi::PyDateTime_TIME_GET_HOUR(p),
                    ffi::PyDateTime_TIME_GET_MINUTE(p),
                    ffi::PyDateTime_TIME_GET_SECOND(p),
                    ffi::PyDateTime_TIME_GET_MICROSECOND(p),
                    mask & SUB_MS_NO_FRACTION != 0,
                );
                return buf.to_str(py).map(Some);
            }
        } else if ffi::PyDelta_CheckExact(p) != 0 {
            if mask & TIMEDELTA != 0 {
                return timedelta(py, o);
            }
        } else if tp == state.decimal.as_ptr() {
            if mask & DECIMAL != 0 {
                return o.str().map(|s| Some(s.into_any())); // _decimal's own __str__
            }
        } else if tp == state.uuid.as_ptr() && mask & UUID != 0 {
            return uuid(py, o);
        }
    }
    Ok(None)
}

/// `DjangoJSONEncoder.default(self, o)`: the same `str`, or the same exception, as Django's.
#[pyfunction]
fn default<'py>(
    py: Python<'py>,
    encoder: &Bound<'py, PyAny>,
    o: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let state = STATE
        .get(py)
        .ok_or_else(|| PyRuntimeError::new_err("dj_encore._encore.init() wasn't called"))?;
    if let Some(out) = format_type(py, state, o)? {
        DEFAULT_RUST.fetch_add(1, Relaxed);
        return Ok(out);
    }
    DEFAULT_STOCK.fetch_add(1, Relaxed);
    state.stock_default.bind(py).call1((encoder, o))
}

/// `json.dumps(o, cls=...)`'s whole output, or None: stock's `encode` must run the call.
///
/// The Python caller has checked the options this can't (`ensure_ascii`, `indent`,
/// `sort_keys`, `iterencode`, `json.encoder`'s functions). `default` is `self.default`: Django's
/// types are formatted here only if it is dj-encore's, bound to this encoder.
#[pyfunction]
fn encode<'py>(
    py: Python<'py>,
    o: &Bound<'py, PyAny>,
    default: &Bound<'py, PyAny>,
    allow_nan: bool,
    item_separator: &Bound<'py, PyAny>,
    key_separator: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let state = STATE
        .get(py)
        .ok_or_else(|| PyRuntimeError::new_err("dj_encore._encore.init() wasn't called"))?;
    let (Some(item_sep), Some(key_sep)) = (
        unsafe { narrow::ascii_bytes(item_separator.as_ptr()) },
        unsafe { narrow::ascii_bytes(key_separator.as_ptr()) },
    ) else {
        GAVE_UP.fetch_add(1, Relaxed);
        return Ok(None);
    };
    let format_types = unsafe {
        let d = default.as_ptr();
        ffi::Py_TYPE(d) as *mut ffi::PyObject == state.method.as_ptr()
            && PyMethod_Function(d) == state.default.as_ptr()
    };
    let mut enc = narrow::Encoder::new(py, state, format_types, allow_nan, item_sep, key_sep);
    if !unsafe { enc.value(o.as_ptr()) } {
        GAVE_UP.fetch_add(1, Relaxed);
        return Ok(None);
    }
    ENCODED.fetch_add(1, Relaxed);
    let out = &enc.out;
    unsafe {
        let s = ffi::PyUnicode_New(out.len() as ffi::Py_ssize_t, 127);
        if s.is_null() {
            return Err(PyErr::fetch(py));
        }
        std::ptr::copy_nonoverlapping(out.as_ptr(), ffi::PyUnicode_DATA(s) as *mut u8, out.len());
        Ok(Some(Bound::from_owned_ptr(py, s)))
    }
}

/// Give the engine Django's `default`, this module's own `default` builtin, and the types it
/// checks by identity. Once per process.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn init(
    py: Python<'_>,
    stock_default: Py<PyAny>,
    default: Py<PyAny>,
    timezone: Py<PyAny>,
    zoneinfo: Py<PyAny>,
    decimal: Py<PyAny>,
    uuid: Py<PyAny>,
) -> PyResult<()> {
    unsafe { ffi::PyDateTime_IMPORT() };
    if unsafe { ffi::PyDateTimeAPI() }.is_null() {
        return Err(PyErr::fetch(py));
    }
    let state = State {
        stock_default,
        default,
        timezone,
        zoneinfo,
        decimal,
        uuid,
        method: py.import("types")?.getattr("MethodType")?.unbind(),
    };
    STATE
        .set(py, state)
        .map_err(|_| PyRuntimeError::new_err("dj_encore._encore.init() was already called"))
}

/// Which types are formatted here, a bitmask (DATETIME = 1 ... UUID = 32), plus the rules
/// this Django's output follows (SUB_MS_NO_FRACTION = 64).
#[pyfunction]
fn set_types(mask: u32) {
    MASK.store(mask, Relaxed);
}

/// (default rust, default stock, encoded, gave up): `default` calls formatted here and those
/// handed to Django's `default`; `encode` calls served whole and those left to stock.
#[pyfunction]
fn stats() -> (u64, u64, u64, u64) {
    (
        DEFAULT_RUST.load(Relaxed),
        DEFAULT_STOCK.load(Relaxed),
        ENCODED.load(Relaxed),
        GAVE_UP.load(Relaxed),
    )
}

#[pyfunction]
fn reset_stats() {
    for counter in [&DEFAULT_RUST, &DEFAULT_STOCK, &ENCODED, &GAVE_UP] {
        counter.store(0, Relaxed);
    }
}

/// A builtin wrapped as an instancemethod: set on a class, `self.default` binds like a Python
/// function's method, and `Class.default` is the plain builtin.
#[pyfunction]
fn as_method<'py>(py: Python<'py>, func: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    unsafe {
        let m = PyInstanceMethod_New(func.as_ptr());
        if m.is_null() {
            return Err(PyErr::fetch(py));
        }
        Ok(Bound::from_owned_ptr(py, m))
    }
}

/// Profiling aid: PyO3's own call overhead (tests/bench/micro.py).
#[pyfunction]
fn noop<'py>(_encoder: &Bound<'py, PyAny>, o: &Bound<'py, PyAny>) -> Bound<'py, PyAny> {
    o.clone()
}

#[pymodule(gil_used = false)]
fn _encore(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(default, m)?)?;
    m.add_function(wrap_pyfunction!(encode, m)?)?;
    m.add_function(wrap_pyfunction!(init, m)?)?;
    m.add_function(wrap_pyfunction!(set_types, m)?)?;
    m.add_function(wrap_pyfunction!(stats, m)?)?;
    m.add_function(wrap_pyfunction!(reset_stats, m)?)?;
    m.add_function(wrap_pyfunction!(as_method, m)?)?;
    m.add_function(wrap_pyfunction!(noop, m)?)?;
    Ok(())
}
