"""Mutation check for the narrow encoder: each mutation is a bug the tests must catch.

Each entry puts one bug back (Rust ones rebuild the extension, ~30 s each), runs
`pytest tests/unit`, requires a failure, and restores the file. Run before changing the
encoder's rules, and add an entry with each bug found (docs/conventions.md).

    .venv/bin/python ci/mutation_check.py
"""

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
RS, PY = ROOT / "src/narrow.rs", ROOT / "python/dj_encore/encoder.py"
M = [
    (RS, "i >= 0x7f", "i > 0x7f", "0x7f copied raw"),
    (
        RS,
        'const HEX: &[u8; 16] = b"0123456789abcdef";',
        'const HEX: &[u8; 16] = b"0123456789ABCDEF";',
        "uppercase hex",
    ),
    (RS, "0xd800 | (v >> 10)", "0xd800 | (v >> 9)", "surrogate pair"),
    (RS, '0x0c => out.extend_from_slice(b"\\\\f"),', "", "\\f not short"),
    (
        RS,
        "} else if k == ffi::Py_True() {",
        "} else if k == ffi::Py_None() && false {",
        "True key as int",
    ),
    (
        RS,
        "if !first {\n                self.out.extend_from_slice(self.item_sep);",
        'if !first {\n                self.out.extend_from_slice(b", ");',
        "dict item separator",
    ),
    (
        RS,
        "            if !self.allow_nan {\n                return false;\n            }",
        "",
        "allow_nan ignored",
    ),
    (
        RS,
        'b"NaN"\n            } else if v > 0.0 {',
        'b"nan"\n            } else if v > 0.0 {',
        "NaN spelling",
    ),
    (
        RS,
        "let is_list = ffi::PyList_CheckExact(o) != 0;",
        "let is_list = ffi::PyList_Check(o) != 0;",
        "list subclasses read in place",
    ),
    (
        RS,
        "if ffi::PyDict_CheckExact(o) != 0 {\n            return self.dict(o);",
        "if ffi::PyDict_Check(o) != 0 {\n            return self.dict(o);",
        "dict subclasses read in place",
    ),
    (
        PY,
        "            and type(self).iterencode is _ITERENCODE\n",
        "",
        "iterencode override ignored",
    ),
    (PY, '            and "iterencode" not in self.__dict__\n', "", "instance iterencode ignored"),
    (
        PY,
        "            and _json_encoder.encode_basestring_ascii is _C_ESCAPE_ASCII\n",
        "",
        "replaced escape ignored",
    ),
    (PY, "            and self.ensure_ascii is True\n", "", "ensure_ascii ignored"),
]


def run(cmd):
    return subprocess.run(cmd, check=False, cwd=ROOT, capture_output=True, text=True)


def build():
    r = run([".venv/bin/maturin", "develop", "--release", "-q"])
    if r.returncode:
        sys.exit("build failed:\n" + r.stderr[-2000:])


survivors = []
for path, old, new, label in M:
    src = path.read_text()
    assert src.count(old) == 1, f"{label}: pattern found {src.count(old)} times"
    path.write_text(src.replace(old, new))
    try:
        if path == RS:
            build()
        r = run(
            [".venv/bin/python", "-m", "pytest", "tests/unit", "-q", "-x", "-p", "no:cacheprovider"]
        )
        caught = r.returncode != 0
        print(f"{'caught  ' if caught else 'SURVIVED'} {label}", flush=True)
        if not caught:
            survivors.append(label)
    finally:
        path.write_text(src)
build()
print("survivors:", survivors or "none")
sys.exit(1 if survivors else 0)
