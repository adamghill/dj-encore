"""Encoding while other threads change the payload (ADR 0008).

On a free-threaded build the narrow encoder locks each list and dict while it reads it; without
those locks this test crashes there. On GIL builds it checks nothing new, but costs little.

The writers only make changes that keep sizes: replacing items and values, which frees what the
encoder may be reading. A change of size makes the narrow encoder give up to stock, and CPython
3.14t's own C encoder can crash on that (it has no locks), which this test isn't about.

The writers run until every reader is done, and each reader makes at least MIN_CALLS calls: on a
busy machine the writers can hold the GIL past any deadline before a reader starts.
"""

import subprocess
import sys
import textwrap

READERS = 4
MIN_CALLS = 25

SCRIPT = textwrap.dedent(
    """
    import datetime as dt, decimal, json, random, sys, threading, time

    import django
    from django.conf import settings

    settings.configure(INSTALLED_APPS=["dj_encore"], USE_TZ=True)
    django.setup()
    from django.core.serializers.json import DjangoJSONEncoder
    from dj_encore.encoder import Stats

    now = dt.datetime.now(dt.UTC)
    rows = [{"id": i, "name": f"n{i}", "at": now, "tags": ["a"] * 3} for i in range(200)]
    payload = {"rows": rows, "total": decimal.Decimal("1.5")}
    seconds, n_readers, min_calls = float(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    stop = time.monotonic() + seconds
    encoded, finished = [], []

    def writer():
        r = random.Random()
        while len(finished) < n_readers:
            i = r.randrange(len(rows))
            if r.random() < 0.5:
                rows[i] = {"id": r.random(), "name": "x" * r.randint(0, 60), "at": now,
                           "tags": [str(r.random())] * 3}
            else:
                row = rows[i]
                row["name"] = "y" * r.randint(0, 60)
                row["tags"] = [now, r.random(), "z" * r.randint(0, 60)]
                row["tags"][r.randrange(3)] = {"k": [now] * 2}

    def reader():
        encoder = DjangoJSONEncoder()
        n = 0
        try:
            while n < min_calls or time.monotonic() < stop:
                json.loads(encoder.encode(payload))
                n += 1
            encoded.append(n)
        finally:
            finished.append(n)

    threads = [threading.Thread(target=f) for f in [writer] * 4 + [reader] * n_readers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if len(encoded) < n_readers:
        sys.exit(1)  # a reader raised: its traceback is on stderr
    print(sum(encoded), Stats.get().encoded)
    """
)


def test_encoding_while_other_threads_change_the_payload():
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, "2", str(READERS), str(MIN_CALLS)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    calls, narrow = map(int, result.stdout.split())
    assert calls >= READERS * MIN_CALLS
    assert narrow > 0  # the narrow encoder served them, not only stock
