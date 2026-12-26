//! The narrow encoder (docs/adr/0011): all of `json.dumps(o, cls=DjangoJSONEncoder)` in Rust,
//! for the values Django payloads are made of, or nothing.
//!
//! It accepts exact `dict`, `list`, `tuple`, `None`, `bool`, `str`/`int`/`float` and their
//! subclasses, dict keys of those types, and the six types phase 1 formats (`crate::format_type`).
//! On anything else it gives up and Python runs stock's `encode` for the whole call.
//!
//! The rule that makes giving up safe: **nothing read or called here runs Python code.** Exact
//! containers are read in place; str/int/float subclasses are read the way `_json.c` reads them
//! (their data, `PyLong_Type.tp_repr`, `PyFloat_Type.tp_repr`), never through overridable
//! methods; Django's types are formatted only when `crate::format_type` can do it without user code.
//! So a discarded attempt is unobservable, and stock then makes every call it would have made.
//! It never raises either: every error case (cycles, depth, digit limits) is a give-up, so error
//! messages and `__notes__` stay stock's.

use pyo3::ffi;
use pyo3::prelude::*;

/// Deeper payloads go to stock (cycles always reach this).
const MAX_DEPTH: u32 = 128;

/// Bytes `ascii_escape_unicode` (`_json.c`, `ensure_ascii=True`) doesn't copy as is.
static ESCAPE: [bool; 256] = {
    let mut t = [false; 256];
    let mut i = 0;
    while i < 256 {
        t[i] = i < 0x20 || i == b'"' as usize || i == b'\\' as usize || i >= 0x7f;
        i += 1;
    }
    t
};

const HEX: &[u8; 16] = b"0123456789abcdef";

/// One code point as `ascii_escape_unichar` writes it.
#[inline]
fn escape_char(out: &mut Vec<u8>, c: u32) {
    match c {
        0x22 => out.extend_from_slice(b"\\\""),
        0x5c => out.extend_from_slice(b"\\\\"),
        0x08 => out.extend_from_slice(b"\\b"),
        0x0c => out.extend_from_slice(b"\\f"),
        0x0a => out.extend_from_slice(b"\\n"),
        0x0d => out.extend_from_slice(b"\\r"),
        0x09 => out.extend_from_slice(b"\\t"),
        0x20..=0x7e => out.push(c as u8),
        0x10000.. => {
            let v = c - 0x10000;
            escape_u16(out, 0xd800 | (v >> 10));
            escape_u16(out, 0xdc00 | (v & 0x3ff));
        }
        _ => escape_u16(out, c),
    }
}

#[inline]
fn escape_u16(out: &mut Vec<u8>, c: u32) {
    out.extend_from_slice(&[
        b'\\',
        b'u',
        HEX[(c >> 12) as usize & 0xf],
        HEX[(c >> 8) as usize & 0xf],
        HEX[(c >> 4) as usize & 0xf],
        HEX[c as usize & 0xf],
    ]);
}

/// The separators as bytes, if they are exact ASCII `str`s (stock writes them unescaped; a
/// non-ASCII one would need a non-ASCII result, which this encoder doesn't build).
pub unsafe fn ascii_bytes<'a>(s: *mut ffi::PyObject) -> Option<&'a [u8]> {
    if ffi::PyUnicode_CheckExact(s) == 0 {
        return None;
    }
    ascii_data(s)
}

/// A str's characters as bytes, if all are ASCII (pyo3-ffi has no `PyUnicode_IS_ASCII` on
/// 3.14; only short strings are checked this way).
unsafe fn ascii_data<'a>(s: *mut ffi::PyObject) -> Option<&'a [u8]> {
    if ffi::PyUnicode_KIND(s) != ffi::PyUnicode_1BYTE_KIND {
        return None;
    }
    let len = ffi::PyUnicode_GET_LENGTH(s) as usize;
    let bytes = std::slice::from_raw_parts(ffi::PyUnicode_DATA(s) as *const u8, len);
    bytes.is_ascii().then_some(bytes)
}

pub struct Encoder<'a, 'py> {
    py: Python<'py>,
    state: &'a crate::State,
    pub out: Vec<u8>,
    /// `self.default` is dj-encore's: Django's types may be formatted here
    format_types: bool,
    allow_nan: bool,
    item_sep: &'a [u8],
    key_sep: &'a [u8],
    depth: u32,
}

impl<'a, 'py> Encoder<'a, 'py> {
    pub fn new(
        py: Python<'py>,
        state: &'a crate::State,
        format_types: bool,
        allow_nan: bool,
        item_sep: &'a [u8],
        key_sep: &'a [u8],
    ) -> Self {
        Encoder {
            py,
            state,
            out: Vec::with_capacity(1024),
            format_types,
            allow_nan,
            item_sep,
            key_sep,
            depth: 0,
        }
    }

    /// `"..."` with `ascii_escape_unicode`'s escaping; `s` is a str or a str subclass, read
    /// directly as `_json.c` does (a subclass's `__str__` is never called).
    unsafe fn string(&mut self, s: *mut ffi::PyObject) {
        let len = ffi::PyUnicode_GET_LENGTH(s) as usize;
        let data = ffi::PyUnicode_DATA(s);
        self.out.push(b'"');
        match ffi::PyUnicode_KIND(s) {
            ffi::PyUnicode_1BYTE_KIND => {
                let bytes = std::slice::from_raw_parts(data as *const u8, len);
                let mut start = 0;
                for (i, &b) in bytes.iter().enumerate() {
                    if ESCAPE[b as usize] {
                        self.out.extend_from_slice(&bytes[start..i]);
                        escape_char(&mut self.out, b as u32);
                        start = i + 1;
                    }
                }
                self.out.extend_from_slice(&bytes[start..]);
            }
            ffi::PyUnicode_2BYTE_KIND => {
                for &u in std::slice::from_raw_parts(data as *const u16, len) {
                    escape_char(&mut self.out, u as u32);
                }
            }
            _ => {
                for &u in std::slice::from_raw_parts(data as *const u32, len) {
                    escape_char(&mut self.out, u);
                }
            }
        }
        self.out.push(b'"');
    }

    /// The ASCII result of a C `tp_repr` (int, float), copied, or false if it failed (an int
    /// past the digit limit: stock raises the same error).
    unsafe fn repr(&mut self, repr: ffi::reprfunc, o: *mut ffi::PyObject) -> bool {
        let r = repr(o);
        if r.is_null() {
            ffi::PyErr_Clear();
            return false;
        }
        let ok = match ascii_data(r) {
            Some(bytes) => {
                self.out.extend_from_slice(bytes);
                true
            }
            None => false,
        };
        ffi::Py_DECREF(r);
        ok
    }

    /// An int or int subclass: `int.__repr__`'s digits (`PyLong_Type.tp_repr`, as `_json.c`).
    unsafe fn int(&mut self, o: *mut ffi::PyObject) -> bool {
        let mut overflow = 0;
        let v = ffi::PyLong_AsLongLongAndOverflow(o, &mut overflow);
        if overflow == 0 {
            if v == -1 && !ffi::PyErr_Occurred().is_null() {
                ffi::PyErr_Clear();
                return false;
            }
            self.out
                .extend_from_slice(itoa::Buffer::new().format(v).as_bytes());
            return true;
        }
        match (*std::ptr::addr_of!(ffi::PyLong_Type)).tp_repr {
            Some(repr) => self.repr(repr, o),
            None => false,
        }
    }

    /// A float or float subclass, as `encoder_encode_float`: `NaN`/`Infinity`/`-Infinity`
    /// (or give up without `allow_nan`: stock raises), else `PyFloat_Type.tp_repr`.
    unsafe fn float(&mut self, o: *mut ffi::PyObject) -> bool {
        let v = ffi::PyFloat_AS_DOUBLE(o);
        if !v.is_finite() {
            if !self.allow_nan {
                return false;
            }
            self.out.extend_from_slice(if v.is_nan() {
                b"NaN"
            } else if v > 0.0 {
                b"Infinity"
            } else {
                b"-Infinity"
            });
            return true;
        }
        match (*std::ptr::addr_of!(ffi::PyFloat_Type)).tp_repr {
            Some(repr) => self.repr(repr, o),
            None => false,
        }
    }

    /// A dict key, coerced as `encoder_encode_key_value`: str, float, True/False/None, int.
    unsafe fn key(&mut self, k: *mut ffi::PyObject) -> bool {
        if ffi::PyUnicode_Check(k) != 0 {
            self.string(k);
            return true;
        }
        // The coerced key is written as a JSON string; none of these forms needs escaping
        self.out.push(b'"');
        let ok = if ffi::PyFloat_Check(k) != 0 {
            self.float(k)
        } else if k == ffi::Py_True() {
            self.out.extend_from_slice(b"true");
            true
        } else if k == ffi::Py_False() {
            self.out.extend_from_slice(b"false");
            true
        } else if k == ffi::Py_None() {
            self.out.extend_from_slice(b"null");
            true
        } else if ffi::PyLong_Check(k) != 0 {
            self.int(k)
        } else {
            false // skipkeys or TypeError: stock decides
        };
        self.out.push(b'"');
        ok
    }

    /// Encode `o`; false = give up. Checks run in `encoder_listencode_obj`'s order.
    pub unsafe fn value(&mut self, o: *mut ffi::PyObject) -> bool {
        if o == ffi::Py_None() {
            self.out.extend_from_slice(b"null");
            return true;
        }
        if o == ffi::Py_True() {
            self.out.extend_from_slice(b"true");
            return true;
        }
        if o == ffi::Py_False() {
            self.out.extend_from_slice(b"false");
            return true;
        }
        if ffi::PyUnicode_Check(o) != 0 {
            self.string(o);
            return true;
        }
        if ffi::PyLong_Check(o) != 0 {
            return self.int(o);
        }
        if ffi::PyFloat_Check(o) != 0 {
            return self.float(o);
        }
        // Lists and tuples: exact only (stock copies a subclass with list(), which can run its
        // __iter__)
        let is_list = ffi::PyList_CheckExact(o) != 0;
        if is_list || ffi::PyTuple_CheckExact(o) != 0 {
            return self.sequence(o, is_list);
        }
        // Dicts: exact only (stock calls a subclass's items())
        if ffi::PyDict_CheckExact(o) != 0 {
            return self.dict(o);
        }
        if ffi::PyList_Check(o) != 0 || ffi::PyTuple_Check(o) != 0 || ffi::PyDict_Check(o) != 0 {
            return false;
        }
        // Everything else is a `default()` call in stock: only Django's types, formatted
        // without user code, and only when `self.default` is dj-encore's
        if !self.format_types {
            return false;
        }
        let bound = Bound::from_borrowed_ptr(self.py, o);
        match crate::format_type(self.py, self.state, &bound) {
            Ok(Some(s)) => {
                // Formatted output is ASCII without characters to escape
                self.out.push(b'"');
                let p = s.as_ptr();
                let len = ffi::PyUnicode_GET_LENGTH(p) as usize;
                let data = ffi::PyUnicode_DATA(p) as *const u8;
                self.out
                    .extend_from_slice(std::slice::from_raw_parts(data, len));
                self.out.push(b'"');
                true
            }
            Ok(None) => false,
            Err(_) => false, // stock raises it again from its own call
        }
    }

    // Free-threaded builds: hold the list's or dict's per-object lock (a critical section) while
    // reading it, as CPython's own json module does from 3.15. On GIL builds
    // `with_critical_section` compiles to nothing. A nested critical section can briefly release
    // an outer one while it waits, which is why the loops also hold references to what they
    // read and re-check sizes (ADR 0008).
    unsafe fn sequence(&mut self, o: *mut ffi::PyObject, is_list: bool) -> bool {
        if !is_list {
            return self.sequence_locked(o, false); // tuples can't change
        }
        let list = pyo3::Borrowed::from_ptr(self.py, o);
        pyo3::sync::critical_section::with_critical_section(&list, || self.sequence_locked(o, true))
    }

    unsafe fn dict(&mut self, o: *mut ffi::PyObject) -> bool {
        let dict = pyo3::Borrowed::from_ptr(self.py, o);
        pyo3::sync::critical_section::with_critical_section(&dict, || self.dict_locked(o))
    }

    /// The caller holds the list's critical section (a tuple needs none).
    unsafe fn sequence_locked(&mut self, o: *mut ffi::PyObject, is_list: bool) -> bool {
        let n = if is_list {
            ffi::PyList_GET_SIZE(o)
        } else {
            ffi::PyTuple_GET_SIZE(o)
        };
        if n == 0 {
            self.out.extend_from_slice(b"[]");
            return true;
        }
        if self.depth == MAX_DEPTH {
            return false;
        }
        self.depth += 1;
        self.out.push(b'[');
        for i in 0..n {
            if i > 0 {
                self.out.extend_from_slice(self.item_sep);
            }
            // With the GIL, nothing here runs Python code, so the list can't change; without it,
            // the list is locked. Either can lapse (a finalizer run by the garbage collector; a
            // nested critical section that waits), so re-check the size before each read and
            // hold a reference to the item while it is encoded. A list that changed gives up.
            if is_list && ffi::PyList_GET_SIZE(o) != n {
                return false;
            }
            let item = Bound::from_borrowed_ptr(
                self.py,
                if is_list {
                    ffi::PyList_GET_ITEM(o, i)
                } else {
                    ffi::PyTuple_GET_ITEM(o, i)
                },
            );
            if !self.value(item.as_ptr()) {
                return false;
            }
        }
        self.out.push(b']');
        self.depth -= 1;
        true
    }

    /// The caller holds the dict's critical section.
    unsafe fn dict_locked(&mut self, o: *mut ffi::PyObject) -> bool {
        let size = ffi::PyDict_Size(o);
        if size == 0 {
            self.out.extend_from_slice(b"{}");
            return true;
        }
        if self.depth == MAX_DEPTH {
            return false;
        }
        self.depth += 1;
        self.out.push(b'{');
        let mut pos: ffi::Py_ssize_t = 0;
        let mut key: *mut ffi::PyObject = std::ptr::null_mut();
        let mut val: *mut ffi::PyObject = std::ptr::null_mut();
        let mut first = true;
        while ffi::PyDict_Next(o, &mut pos, &mut key, &mut val) != 0 {
            // As for lists: hold the key and value while encoding them, and give up if the
            // dict changed size
            let (key, val) = (
                Bound::from_borrowed_ptr(self.py, key),
                Bound::from_borrowed_ptr(self.py, val),
            );
            if !first {
                self.out.extend_from_slice(self.item_sep);
            }
            first = false;
            if !self.key(key.as_ptr()) {
                return false;
            }
            self.out.extend_from_slice(self.key_sep);
            if !self.value(val.as_ptr()) {
                return false;
            }
            if ffi::PyDict_Size(o) != size {
                return false;
            }
        }
        self.out.push(b'}');
        self.depth -= 1;
        true
    }
}
