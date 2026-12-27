"""dj-encore on its own, where a Django project meets it: stock vs dj-encore end to end.

    just bench-django

Each case is something a project does without knowing dj-encore is there: a JsonResponse view
through the test client (URL routing, middleware, the ORM on in-memory SQLite), a JSONField
write with `encoder=DjangoJSONEncoder`, a template's `json_script`, `serializers.serialize`
(what `dumpdata` runs), and Django REST framework's views as shipped and with DjangoJSONEncoder
(tests/benchapp/urls.py). Stock's output is checked identical first. The speedup is of the whole
case, so it shows what the encoder's share of a request is worth, not the encoder alone
(`just bench` measures that).
"""

import contextlib
import datetime as dt
import decimal
import gc
import statistics
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=["dj_encore", "benchapp"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    ROOT_URLCONF="benchapp.urls",
    MIDDLEWARE=[
        "django.middleware.security.SecurityMiddleware",
        "django.middleware.common.CommonMiddleware",
        "django.middleware.clickjacking.XFrameOptionsMiddleware",
    ],
    TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates"}],
    ALLOWED_HOSTS=["testserver"],
    USE_TZ=True,
    TIME_ZONE="America/Chicago",
    SECRET_KEY="x",
    DEBUG=False,
    # DRF without django.contrib.auth: no authentication or permission classes to run
    REST_FRAMEWORK={
        "DEFAULT_AUTHENTICATION_CLASSES": [],
        "DEFAULT_PERMISSION_CLASSES": [],
        "UNAUTHENTICATED_USER": None,
    },
)
django.setup()

from django.core import serializers
from django.db import connection, transaction
from django.test import Client

from benchapp.models import Car
from dj_encore import stock

N = 10_000
BASE = dt.datetime(2026, 3, 8, 7, 30, 15, 123456, tzinfo=dt.UTC)


def specs(i):
    """A JSONField value with Django's types in it, as an app stores an audit trail or a form."""
    return {
        "trim": "LX",
        "msrp": decimal.Decimal(f"{20000 + i}.99"),
        "inspected_at": BASE - dt.timedelta(days=i % 365),
        "warranty": dt.timedelta(days=365 * 3),
        "dealer": uuid.UUID(int=i % 50),
        "options": ["sunroof", "heated seats"],
    }


def car(i):
    return Car(
        uuid=uuid.UUID(int=i),
        vin=f"VIN-{i:05}",
        owner=f"Owner {i} é",
        year=2010 + i % 15,
        color="Red",
        price=decimal.Decimal(f"{i}.50"),
        created_at=BASE + dt.timedelta(seconds=i),
        updated_at=BASE + dt.timedelta(seconds=i, milliseconds=7),
        specs=specs(i),
    )


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(Car)
    Car.objects.bulk_create([car(i) for i in range(N)], batch_size=1000)


client = Client()


def get(url):
    def run():
        response = client.get(url)
        assert response.status_code == 200, (url, response.status_code)
        return response.content

    return run


def rolled_back(fn):
    """A write timed without keeping it: each run starts from the same table."""

    def run():
        with transaction.atomic():
            out = fn()
            transaction.set_rollback(True)
        return out

    return run


def jsonfield_bulk_create(n):
    cars = [car(N + i) for i in range(n)]
    field = Car._meta.get_field("specs")

    def check():
        # What the database is sent: the field's prepared value
        return [field.get_db_prep_save(c.specs, connection) for c in cars]

    return rolled_back(lambda: Car.objects.bulk_create(cars)), check


def jsonfield_save():
    row = car(N)

    def write():
        row.pk = None
        row.save()
        return Car.objects.filter(pk=row.pk).values_list("specs", flat=True).get()

    return rolled_back(write)


def serialize(n):
    rows = []  # fetched once, after setup(): this times the serializer, not the query

    def run():
        if not rows:
            rows.extend(Car.objects.all()[:n])
        return serializers.serialize("json", rows)

    return run


CASES = {  # label: fn returning the output to compare with stock's, or (fn, check)
    "GET /cars/1 (detail, one row + JSONField)": get("/cars/1"),
    "GET /cars?limit=25 (a page of an API)": get("/cars?limit=25"),
    "GET /cars?limit=100": get("/cars?limit=100"),
    "GET /cars?limit=1000": get("/cars?limit=1000"),
    "GET /cars?limit=10000 (an export)": get("/cars?limit=10000"),
    "GET /page?limit=100 (json_script)": get("/page?limit=100"),
    "JSONField: save() one row": jsonfield_save(),
    "JSONField: bulk_create 1,000 rows": jsonfield_bulk_create(1000),
    "serializers.serialize json, 1,000 rows": serialize(1000),
    "DRF ModelSerializer, 1,000 rows": get("/drf/serializer?limit=1000"),
    "DRF Response(values()), 1,000 rows": get("/drf/values?limit=1000"),
    "DRF Response(values()), DjangoJSONEncoder": get("/drf/values-django-encoder?limit=1000"),
}


def timed_pair(fn, budget=1.0):
    """Median ms per call, (stock, dj-encore), over batches of ~20 ms after a warm-up. The two
    alternate, and swap which goes first, so drift and order don't count for either."""
    # Each switch gives DjangoJSONEncoder a new type version, and CPython 3.13+ stops caching a
    # type's lookups after 1,000: ~50 a case, so ~600 in all. Mind that if the budget grows.
    sides = (stock, contextlib.nullcontext)
    for side in sides:
        with side():
            for _ in range(3):
                fn()
    start = time.perf_counter()
    fn()
    one = time.perf_counter() - start
    number = max(1, int(0.02 / max(one, 1e-9)))
    times = ([], [])
    for i in range(max(8, int(budget / 2 / max(one * number, 1e-9)))):
        for side in (0, 1) if i % 2 == 0 else (1, 0):
            with sides[side]():
                gc.collect()  # else a periodic collection can land on one side's turns
                start = time.perf_counter()
                for _ in range(number):
                    fn()
                times[side].append((time.perf_counter() - start) / number)
    return tuple(statistics.median(t) * 1000 for t in times)


def main():
    setup()
    words = [w.lower() for w in sys.argv[1:]]
    print(f"{'case':44}{'stock ms':>11}{'encore ms':>11}{'saved ms':>10}{'speedup':>9}")
    for label, fn in CASES.items():
        if words and not all(w in label.lower() for w in words):
            continue
        fn, check = fn if isinstance(fn, tuple) else (fn, fn)
        fast = check()
        with stock():
            assert check() == fast, f"{label}: output differs"
        stock_ms, encore_ms = timed_pair(fn)
        print(
            f"{label:44}{stock_ms:>11.3f}{encore_ms:>11.3f}{stock_ms - encore_ms:>10.3f}"
            f"{stock_ms / encore_ms:>8.2f}x"
        )


if __name__ == "__main__":
    main()
