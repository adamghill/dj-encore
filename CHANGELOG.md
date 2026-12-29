# Changelog

## Unreleased

## 0.1.0

First release: Django's `DjangoJSONEncoder` in Rust, with the same output and errors as stock
Django.

- Add `"dj_encore"` for `INSTALLED_APPS`. It speeds up everything that encodes with
  `DjangoJSONEncoder`: `JsonResponse`, `json_script`, `JSONField(encoder=DjangoJSONEncoder)` and
  the JSON serializers.
- Add a Rust encoder for whole payloads of dicts, lists, strings, numbers, booleans, `None` and
  Django's `datetime`, `date`, `time`, `timedelta`, `Decimal` and `UUID` values. Any other
  payload goes to stock's encoder, with those Django types still formatted in Rust.
- Add `dj_encore.dumps()` and `dj_encore.DjangoJSONEncoder`, to use it without the patch.
- Add the `DJ_ENCORE` setting, with `ENABLED`, `PATCH`, `TYPES` and `ENCODE_PAYLOAD`.
- Add a startup check that leaves a type to Django, with a warning, if its output differs from
  the installed Django's.
- Add support for Python 3.11 to 3.15 and Django 5.2, 6.0 and 6.1.
