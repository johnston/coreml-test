#!/usr/bin/env python3
"""Test harness for count_people.swift.

Run: python3 tests/run.py

Real fixtures: drop tests/fixtures/<name>.mp4 (or .mov, .m4v) plus
tests/fixtures/<name>.expected.json with {"max_count": N, "tolerance": 0}.

A synthetic blank-frame fixture is generated on first run for the
schema/determinism/perf-baseline tests so the harness is useful before
any real fixtures are added.

Exit codes: 0 all pass, 1 at least one failure, 2 harness error.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "count_people.swift"
TESTS_DIR = ROOT / "tests"
FIXTURES = TESTS_DIR / "fixtures"
BASELINE_PATH = TESTS_DIR / "baseline.json"
GEN_SAMPLE = TESTS_DIR / "gen_sample.swift"
SYNTHETIC = FIXTURES / "_synthetic_blank.mp4"
REQUIRED_KEYS = {
    "source",
    "max_count",
    "at_frame_time_seconds",
    "sampled_frames",
    "sample_fps",
    "video_duration_seconds",
}

BINARY: Path | None = None
results: list[tuple[str, str, str, str]] = []


def record(group: str, name: str, status: str, detail: str = "") -> None:
    results.append((group, name, status, detail))
    marker = {"pass": "ok  ", "fail": "FAIL", "skip": "skip"}[status]
    suffix = f" — {detail}" if detail else ""
    print(f"  {marker} [{group}] {name}{suffix}")


def run_cli(*args: str, timeout: float = 300) -> tuple[int, str, str]:
    assert BINARY is not None
    proc = subprocess.run(
        [str(BINARY), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.returncode, proc.stdout, proc.stderr


def parse_json(s: str) -> dict | None:
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return None


def validate_schema(d: dict) -> str | None:
    missing = REQUIRED_KEYS - set(d.keys())
    if missing:
        return f"missing keys: {sorted(missing)}"
    if not isinstance(d["max_count"], int) or d["max_count"] < 0:
        return f"max_count invalid: {d['max_count']!r}"
    if not isinstance(d["at_frame_time_seconds"], (int, float)):
        return f"at_frame_time_seconds not number: {d['at_frame_time_seconds']!r}"
    if not isinstance(d["sampled_frames"], int) or d["sampled_frames"] < 0:
        return f"sampled_frames invalid: {d['sampled_frames']!r}"
    if not isinstance(d["sample_fps"], (int, float)) or d["sample_fps"] <= 0:
        return f"sample_fps invalid: {d['sample_fps']!r}"
    if not isinstance(d["video_duration_seconds"], (int, float)):
        return f"video_duration_seconds not number: {d['video_duration_seconds']!r}"
    if not isinstance(d["source"], str):
        return f"source not string: {d['source']!r}"
    return None


def cli_tests() -> None:
    print("\n== CLI ==")

    rc, _, err = run_cli()
    record(
        "cli", "no args",
        "pass" if rc == 2 and "usage" in err else "fail",
        "" if (rc == 2 and "usage" in err) else f"rc={rc} err={err!r}",
    )

    rc, _, err = run_cli("/nonexistent/no_such.mp4")
    ok = rc == 1 and "file not found" in err
    record("cli", "missing file", "pass" if ok else "fail",
           "" if ok else f"rc={rc} err={err!r}")

    rc, _, _ = run_cli("/x.mp4", "--fps", "abc")
    record("cli", "non-numeric --fps", "pass" if rc == 2 else "fail", f"rc={rc}")

    rc, _, _ = run_cli("/x.mp4", "--fps", "-1")
    record("cli", "negative --fps", "pass" if rc == 2 else "fail", f"rc={rc}")

    rc, _, _ = run_cli("/x.mp4", "--fps", "0")
    record("cli", "zero --fps", "pass" if rc == 2 else "fail", f"rc={rc}")

    rc, _, _ = run_cli("/x.mp4", "--bogus")
    record("cli", "unknown flag", "pass" if rc == 2 else "fail", f"rc={rc}")

    rc, _, err = run_cli("--help")
    ok = rc == 2 and "usage" in err
    record("cli", "--help", "pass" if ok else "fail", f"rc={rc}")


def ensure_synthetic() -> bool:
    if SYNTHETIC.exists():
        return True
    FIXTURES.mkdir(parents=True, exist_ok=True)
    print(f"\n== Generating synthetic fixture at {SYNTHETIC.relative_to(ROOT)} ==")
    proc = subprocess.run(
        ["swift", str(GEN_SAMPLE), str(SYNTHETIC)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not SYNTHETIC.exists():
        print(f"  generator failed: {proc.stderr}", file=sys.stderr)
        return False
    return True


def schema_test() -> float | None:
    print("\n== Schema ==")
    if not ensure_synthetic():
        record("schema", "synthetic run", "skip", "generator failed")
        return None
    t0 = time.perf_counter()
    rc, out, err = run_cli(str(SYNTHETIC), "--fps", "2")
    elapsed = time.perf_counter() - t0
    if rc != 0:
        record("schema", "synthetic run", "fail", f"rc={rc} err={err!r}")
        return None
    record("schema", "synthetic run", "pass", f"{elapsed:.2f}s")
    d = parse_json(out)
    if d is None:
        record("schema", "json parses", "fail", f"not JSON: {out!r}")
        return elapsed
    record("schema", "json parses", "pass")
    schema_err = validate_schema(d)
    if schema_err:
        record("schema", "schema valid", "fail", schema_err)
    else:
        record("schema", "schema valid", "pass")
    if d.get("max_count") == 0:
        record("schema", "blank video = 0 people", "pass")
    else:
        record("schema", "blank video = 0 people", "fail", f"got {d.get('max_count')}")
    return elapsed


def find_real_fixtures() -> list[Path]:
    if not FIXTURES.exists():
        return []
    return sorted(
        p for p in FIXTURES.iterdir()
        if p.suffix.lower() in {".mp4", ".mov", ".m4v"}
        and not p.name.startswith("_synthetic_")
    )


def load_baseline() -> dict[str, float]:
    if BASELINE_PATH.exists():
        try:
            data = json.loads(BASELINE_PATH.read_text())
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def save_baseline(timings: dict[str, float]) -> None:
    BASELINE_PATH.write_text(json.dumps(timings, indent=2, sort_keys=True) + "\n")


def accuracy_and_perf_tests(synthetic_elapsed: float | None) -> dict[str, float]:
    print("\n== Accuracy & Performance ==")
    timings: dict[str, float] = {}
    if synthetic_elapsed is not None:
        timings[SYNTHETIC.name] = round(synthetic_elapsed, 3)

    fixtures = find_real_fixtures()
    if not fixtures:
        record(
            "accuracy", "real fixtures", "skip",
            f"drop *.mp4 + *.expected.json into {FIXTURES.relative_to(ROOT)}",
        )
    baseline = load_baseline()

    for video in fixtures:
        expected_file = video.parent / f"{video.stem}.expected.json"
        if not expected_file.exists():
            record("accuracy", video.name, "skip", f"no {expected_file.name}")
            continue
        try:
            exp = json.loads(expected_file.read_text())
        except json.JSONDecodeError as e:
            record("accuracy", video.name, "fail", f"bad expected.json: {e}")
            continue
        expected_max = exp.get("max_count")
        tolerance = exp.get("tolerance", 0)
        if not isinstance(expected_max, int):
            record("accuracy", video.name, "fail",
                   "expected.json must contain integer max_count")
            continue

        t0 = time.perf_counter()
        rc, out, err = run_cli(str(video))
        elapsed = time.perf_counter() - t0
        timings[video.name] = round(elapsed, 3)

        if rc != 0:
            record("accuracy", video.name, "fail", f"rc={rc} err={err!r}")
            continue
        d = parse_json(out)
        if d is None:
            record("accuracy", video.name, "fail", "non-JSON output")
            continue
        schema_err = validate_schema(d)
        if schema_err:
            record("accuracy", video.name, "fail", schema_err)
            continue
        actual = d["max_count"]
        diff = abs(actual - expected_max)
        if diff <= tolerance:
            record("accuracy", video.name, "pass",
                   f"got {actual} (expected {expected_max}±{tolerance}) in {elapsed:.2f}s")
        else:
            record("accuracy", video.name, "fail",
                   f"got {actual}, expected {expected_max}±{tolerance} (off by {diff})")

    for name, elapsed in timings.items():
        prev = baseline.get(name)
        if prev is None:
            record("perf", name, "skip", f"recording new baseline {elapsed:.2f}s")
        else:
            ratio = elapsed / prev if prev > 0 else 1.0
            detail = f"{elapsed:.2f}s vs baseline {prev:.2f}s ({ratio:.2f}x)"
            if ratio > 2.0:
                record("perf", name, "fail", detail)
            else:
                record("perf", name, "pass", detail)

    return timings


def determinism_tests() -> None:
    print("\n== Determinism ==")
    targets: list[Path] = []
    if SYNTHETIC.exists():
        targets.append(SYNTHETIC)
    targets.extend(find_real_fixtures())
    if not targets:
        record("determinism", "any", "skip", "no fixtures")
        return
    for video in targets:
        try:
            rc1, out1, _ = run_cli(str(video))
            rc2, out2, _ = run_cli(str(video))
        except subprocess.TimeoutExpired:
            record("determinism", video.name, "fail", "timeout")
            continue
        if rc1 == 0 and rc2 == 0 and out1 == out2:
            record("determinism", video.name, "pass")
        else:
            record(
                "determinism", video.name, "fail",
                f"rc1={rc1} rc2={rc2} same={out1 == out2}",
            )


def build_binary(tmpdir: Path) -> Path:
    binary = tmpdir / "count_people"
    print(f"== Building {SCRIPT.name} ==")
    proc = subprocess.run(
        ["swiftc", "-O", str(SCRIPT), "-o", str(binary)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"compile failed:\n{proc.stderr}")
    return binary


def main() -> int:
    global BINARY
    if not SCRIPT.exists():
        print(f"missing {SCRIPT}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        try:
            BINARY = build_binary(Path(tmp))
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 2

        cli_tests()
        synthetic_elapsed = schema_test()
        timings = accuracy_and_perf_tests(synthetic_elapsed)
        determinism_tests()

        if timings:
            merged = load_baseline() | timings
            save_baseline(merged)

    fails = sum(1 for _, _, s, _ in results if s == "fail")
    passes = sum(1 for _, _, s, _ in results if s == "pass")
    skips = sum(1 for _, _, s, _ in results if s == "skip")
    total = len(results)
    print(f"\nSummary: {passes} passed, {fails} failed, {skips} skipped ({total} total)")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
