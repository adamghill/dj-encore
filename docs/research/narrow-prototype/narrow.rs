//! PROTOTYPE (ADR 0011): a narrow encoder for exact builtins, giving up before any user code.
//!
//! Handles `json.dumps(o, cls=DjangoJSONEncoder)` with JsonResponse's default options when `o`
//! is built only from exact dict (exact str keys), list, tuple, str, int, float, bool, None and
//! the six types phase 1 formats. Anything else: return None, and Python runs stock for the
//! whole call. Nothing read here runs Python code, so a discarded attempt isn't observable.

use pyo3::ffi;
use pyo3::prelude::*;

const MAX_DEPTH: u32 = 128;

/// Bytes that can't be copied as-is inside a JSON string with ensure_ascii=True.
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

pub struct Enc<'py> {
    py: Python<'py>,
    pub out: Vec<u8>,
    native_types: bool,
    depth: u32,
    item_sep: Vec<u8>,
    key_sep: Vec<u8>,
}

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

impl<'py> Enc<'py> {
    pub fn new(py: Python<'py>, native_types: bool, item_sep: &str, key_sep: &str) -> Self {
        Enc {
            py,
            out: Vec::with_capacity(4096),
            native_types,
            depth: 0,
            item_sep: item_sep.as_bytes().to_vec(),
            key_sep: key_sep.as_bytes().to_vec(),
        }
    }

    /// `"..."`, escaped as `_json.c`'s `ascii_escape_unicode`.
    unsafe fn string(&mut self, s: *mut ffi::PyObject) {
        let len = ffi::PyUnicode_GET_LENGTH(s) as usize;
        let kind = ffi::PyUnicode_KIND(s);
        let data = ffi::PyUnicode_DATA(s);
        self.out.push(b'"');
        if kind == ffi::PyUnicode_1BYTE_KIND {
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
        } else if kind == ffi::PyUnicode_2BYTE_KIND {
            let units = std::slice::from_raw_parts(data as *const u16, len);
            for &u in units {
                escape_char(&mut self.out, u as u32);
            }
        } else {
            let units = std::slice::from_raw_parts(data as *const u32, len);
            for &u in units {
                escape_char(&mut self.out, u);
            }
        }
        self.out.push(b'"');
    }

    /// A `str` that is the result of a C repr: always ASCII, never escaped.
    unsafe fn raw_ascii(&mut self, s: *mut ffi::PyObject) {
        let len = ffi::PyUnicode_GET_LENGTH(s) as usize;
        let data = ffi::PyUnicode_DATA(s) as *const u8;
        self.out.extend_from_slice(std::slice::from_raw_parts(data, len));
    }

    /// Calls a C `tp_repr` (float, int): no Python code. A failure (an int over the digit
    /// limit) means give up; stock raises the same.
    unsafe fn repr(&mut self, f: Option<ffi::reprfunc>, o: *mut ffi::PyObject) -> bool {
        let Some(f) = f else { return false };
        let r = f(o);
        if r.is_null() {
            ffi::PyErr_Clear();
            return false;
        }
        self.raw_ascii(r);
        ffi::Py_DECREF(r);
        true
    }

    /// Encode `o`; false = give up (nothing user-visible happened).
    pub unsafe fn value(&mut self, state: &crate::State, o: *mut ffi::PyObject) -> bool {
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
        let tp = ffi::Py_TYPE(o);
        if tp == std::ptr::addr_of_mut!(ffi::PyUnicode_Type) {
            self.string(o);
            return true;
        }
        if tp == std::ptr::addr_of_mut!(ffi::PyLong_Type) {
            let mut overflow = 0;
            let v = ffi::PyLong_AsLongLongAndOverflow(o, &mut overflow);
            if overflow == 0 {
                let mut b = itoa::Buffer::new();
                self.out.extend_from_slice(b.format(v).as_bytes());
                return true;
            }
            return self.repr((*tp).tp_repr, o);
        }
        if tp == std::ptr::addr_of_mut!(ffi::PyFloat_Type) {
            let v = ffi::PyFloat_AS_DOUBLE(o);
            if v.is_nan() {
                self.out.extend_from_slice(b"NaN");
            } else if v.is_infinite() {
                self.out.extend_from_slice(if v > 0.0 { b"Infinity" } else { b"-Infinity" });
            } else {
                return self.repr((*tp).tp_repr, o);
            }
            return true;
        }
        let is_list = tp == std::ptr::addr_of_mut!(ffi::PyList_Type);
        if is_list || tp == std::ptr::addr_of_mut!(ffi::PyTuple_Type) {
            let n = if is_list { ffi::PyList_GET_SIZE(o) } else { ffi::PyTuple_GET_SIZE(o) };
            if n == 0 {
                self.out.extend_from_slice(b"[]");
                return true;
            }
            self.depth += 1;
            if self.depth > MAX_DEPTH {
                return false;
            }
            self.out.push(b'[');
            for i in 0..n {
                if i > 0 {
                    self.out.extend_from_slice(&self.item_sep);
                }
                // Re-read each item: the list can't change (no Python code runs here)
                let item = if is_list { ffi::PyList_GET_ITEM(o, i) } else { ffi::PyTuple_GET_ITEM(o, i) };
                if !self.value(state, item) {
                    return false;
                }
            }
            self.out.push(b']');
            self.depth -= 1;
            return true;
        }
        if tp == std::ptr::addr_of_mut!(ffi::PyDict_Type) {
            if ffi::PyDict_Size(o) == 0 {
                self.out.extend_from_slice(b"{}");
                return true;
            }
            self.depth += 1;
            if self.depth > MAX_DEPTH {
                return false;
            }
            self.out.push(b'{');
            let mut pos: ffi::Py_ssize_t = 0;
            let mut key: *mut ffi::PyObject = std::ptr::null_mut();
            let mut val: *mut ffi::PyObject = std::ptr::null_mut();
            let mut first = true;
            while ffi::PyDict_Next(o, &mut pos, &mut key, &mut val) != 0 {
                if ffi::Py_TYPE(key) != std::ptr::addr_of_mut!(ffi::PyUnicode_Type) {
                    return false; // int/float/bool/None keys: stock coerces them; give up
                }
                if !first {
                    self.out.extend_from_slice(&self.item_sep);
                }
                first = false;
                self.string(key);
                self.out.extend_from_slice(&self.key_sep);
                if !self.value(state, val) {
                    return false;
                }
            }
            self.out.push(b'}');
            self.depth -= 1;
            return true;
        }
        // Django's types, formatted by phase 1's code, only when self.default is dj-encore's
        if !self.native_types {
            return false;
        }
        let bound = Bound::from_borrowed_ptr(self.py, o);
        match crate::native(self.py, state, &bound) {
            Ok(Some(s)) => {
                self.out.push(b'"');
                self.raw_ascii(s.as_ptr());
                self.out.push(b'"');
                true
            }
            Ok(None) => false,
            Err(_) => false, // stock reproduces it
        }
    }
}
