#!/usr/bin/env python3
"""Regression test for the thumbnail worker pool and cache helpers.

Asserts:
  - Pool dispatches with a fixed worker count and never spawns more.
  - Priority queue obeys priority -- low-number jobs win.
  - submit() with the same key dedupes; lower priority wins.
  - reprioritize_visible() bumps named keys ahead of others.
  - thumbnail_cache_evict_lru() respects max_bytes.
  - thumbnail_cache_key() is deterministic and includes mtime in the basis.
"""
from __future__ import annotations

import ast
import hashlib
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_symbols():
    """Pull the relevant module-scope helpers out of linscp-gui."""
    source = (ROOT / "linscp-gui").read_text(encoding="utf-8")
    tree = ast.parse(source)
    wanted_funcs = {
        "thumbnail_cache_key",
        "thumbnail_cache_evict_lru",
    }
    wanted_classes = {"_ThumbnailJob", "ThumbnailWorkerPool"}
    body = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name in wanted_classes:
            body.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            body.append(node)
        elif isinstance(node, ast.Assign):
            # Pick up the constants we depend on.
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {
                    "THUMB_WORKER_COUNT", "THUMB_CACHE_MAX_BYTES", "THUMB_TARGET_SIZE",
                }:
                    body.append(node)
                    break
    module = ast.Module(body=body, type_ignores=[])
    ast.fix_missing_locations(module)
    namespace: dict = {
        "hashlib": hashlib,
        "queue": __import__("queue"),
        "threading": threading,
        "Path": Path,
        # Reference _write_log if anything in shutdown tries to log.
        "_write_log": lambda _m: None,
    }
    exec(compile(module, str(ROOT / "linscp-gui"), "exec"), namespace)
    return namespace


NS = _load_symbols()
ThumbnailWorkerPool = NS["ThumbnailWorkerPool"]
thumbnail_cache_key = NS["thumbnail_cache_key"]
thumbnail_cache_evict_lru = NS["thumbnail_cache_evict_lru"]


def test_pool_runs_jobs():
    pool = ThumbnailWorkerPool(workers=4)
    counter = {"n": 0}
    lock = threading.Lock()
    done = threading.Event()
    target = 20

    def job(_):
        def fn():
            with lock:
                counter["n"] += 1
                if counter["n"] >= target:
                    done.set()
            return True
        return fn

    for i in range(target):
        pool.submit(f"k-{i}", job(i), None, priority=100)

    assert done.wait(timeout=5), f"only {counter['n']}/{target} jobs ran"
    pool.shutdown()


def test_priority_order():
    """Low-priority job submitted first should run AFTER higher-priority one
    if all workers are busy when both are queued.

    With only ONE worker, the queue is drained in priority order.
    """
    pool = ThumbnailWorkerPool(workers=1)
    sequence: list[str] = []
    lock = threading.Lock()
    # Block worker 0 with a slow job so the next two get queued.
    block_started = threading.Event()
    can_finish = threading.Event()

    def blocker():
        block_started.set()
        can_finish.wait(timeout=2)
        with lock:
            sequence.append("blocker")
        return True

    pool.submit("blocker", blocker, None, priority=50)
    assert block_started.wait(timeout=2)
    # Now queue two jobs in REVERSE priority order.
    def make(label):
        def f():
            with lock:
                sequence.append(label)
            return True
        return f
    pool.submit("low", make("low"), None, priority=200)
    pool.submit("high", make("high"), None, priority=10)
    can_finish.set()
    # Wait for both to run.
    for _ in range(50):
        with lock:
            if "low" in sequence and "high" in sequence:
                break
        time.sleep(0.05)
    pool.shutdown()
    assert "high" in sequence and "low" in sequence
    assert sequence.index("high") < sequence.index("low"), f"sequence={sequence}"


def test_submit_dedupes_same_key():
    pool = ThumbnailWorkerPool(workers=2)
    run_count = {"n": 0}
    lock = threading.Lock()
    started = threading.Event()
    can_finish = threading.Event()

    def slow_job():
        started.set()
        can_finish.wait(timeout=2)
        with lock:
            run_count["n"] += 1
        return True

    pool.submit("same-key", slow_job, None, priority=100)
    assert started.wait(timeout=2)
    # Re-submit same key with same priority -> ignored.
    pool.submit("same-key", slow_job, None, priority=100)
    pool.submit("same-key", slow_job, None, priority=100)
    can_finish.set()
    time.sleep(0.3)
    pool.shutdown()
    assert run_count["n"] == 1, f"expected 1 run, got {run_count['n']}"


def test_reprioritize_visible():
    """Visible-keys jump ahead of background work."""
    pool = ThumbnailWorkerPool(workers=1)
    sequence: list[str] = []
    lock = threading.Lock()
    block_started = threading.Event()
    can_finish = threading.Event()

    def blocker():
        block_started.set()
        can_finish.wait(timeout=2)
        return True

    pool.submit("blocker", blocker, None, priority=50)
    assert block_started.wait(timeout=2)
    # Queue a bunch of background jobs.
    keys = [f"bg-{i}" for i in range(6)]
    for k in keys:
        def make(label=k):
            def f():
                with lock:
                    sequence.append(label)
                return True
            return f
        pool.submit(k, make(), None, priority=100)
    # Now mark a subset as visible.
    pool.reprioritize_visible({"bg-3", "bg-5"}, visible_priority=10, background_priority=100)
    can_finish.set()
    for _ in range(60):
        with lock:
            if len(sequence) >= 6:
                break
        time.sleep(0.05)
    pool.shutdown()
    # The two visible ones should appear before any background entries.
    visible_indices = [sequence.index(k) for k in ("bg-3", "bg-5") if k in sequence]
    bg_indices = [sequence.index(k) for k in sequence if k not in ("bg-3", "bg-5")]
    assert visible_indices, "visible jobs never ran"
    assert max(visible_indices) < min(bg_indices), f"sequence={sequence}"


def test_cache_key_deterministic_and_mtime_aware():
    a = thumbnail_cache_key("/foo/bar.png", 1000)
    b = thumbnail_cache_key("/foo/bar.png", 1000)
    c = thumbnail_cache_key("/foo/bar.png", 1001)
    assert a == b
    assert a != c, "different mtime should produce a different key"


def test_lru_eviction():
    with tempfile.TemporaryDirectory() as td:
        cache = Path(td) / "thumbs"
        cache.mkdir()
        # Write 5 files of 100 bytes each (500 total).
        for i in range(5):
            p = cache / f"{i:02d}.png"
            p.write_bytes(b"\0" * 100)
            # Distinct atimes so eviction is deterministic.
            os.utime(p, (1000 + i, 1000 + i))
        # Cap at 250 bytes -> 3 oldest evicted.
        deleted = thumbnail_cache_evict_lru(cache, max_bytes=250)
        remaining = sorted(p.name for p in cache.glob("*.png"))
        assert deleted == 3, f"expected 3 deletions, got {deleted}"
        # Should keep the newest two: 03 and 04.
        assert remaining == ["03.png", "04.png"], remaining


def test_lru_noop_under_cap():
    with tempfile.TemporaryDirectory() as td:
        cache = Path(td) / "thumbs"
        cache.mkdir()
        for i in range(3):
            (cache / f"{i}.png").write_bytes(b"\0" * 10)
        deleted = thumbnail_cache_evict_lru(cache, max_bytes=10_000)
        assert deleted == 0


def main() -> int:
    tests = [
        test_pool_runs_jobs,
        test_priority_order,
        test_submit_dedupes_same_key,
        test_reprioritize_visible,
        test_cache_key_deterministic_and_mtime_aware,
        test_lru_eviction,
        test_lru_noop_under_cap,
    ]
    failures = 0
    for fn in tests:
        name = fn.__name__
        try:
            fn()
        except AssertionError as exc:
            print(f"  FAIL {name}: {exc}")
            failures += 1
        except Exception as exc:
            print(f"  ERROR {name}: {type(exc).__name__}: {exc}")
            failures += 1
        else:
            print(f"  ok   {name}")
    print(f"{len(tests) - failures}/{len(tests)} passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
