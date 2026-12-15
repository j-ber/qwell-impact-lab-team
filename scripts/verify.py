#!/usr/bin/env python3
"""Run the local validation gate and save a receipt under .evidence/.

This runner intentionally has no third-party dependencies. Individual checks
remain independently runnable; see docs/harness.md for their coverage.
"""

import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = [
    ("python-syntax", ["-m", "compileall", "-q", "mock-api", "starter", "tools"]),
    ("data-integrity", ["tools/check_data.py"]),
    ("data-generation", ["tools/check_generation.py"]),
    ("story-timeline", ["tools/ext/check_story.py"]),
    ("volunteer-journey", ["tools/ext/check_volunteer_journey.py"]),
    ("fundraising", ["tools/ext/check_fundraising.py"]),
    ("impact-dashboard", ["tools/ext/check_dashboard.py"]),
    ("privacy-recovery", ["tools/ext/check_recovery.py"]),
    ("scorer-selftests", ["tools/test_scorers.py"]),
    ("mock-api-smoke", ["tools/smoke_test_api.py"]),
]


def evidence_dir() -> Path:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = ROOT / ".evidence"
    base.mkdir(parents=True, exist_ok=True)
    for suffix in range(100):
        label = stamp if suffix == 0 else "{}-{:02d}".format(stamp, suffix)
        path = base / ("run." + label)
        try:
            path.mkdir()
            return path
        except FileExistsError:
            continue
    raise RuntimeError("Could not allocate a unique .evidence run directory")


def revision() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
    except OSError:
        return "unavailable"
    return result.stdout.strip() if result.returncode == 0 else "unavailable"


def main() -> int:
    out = evidence_dir()
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    results = []
    print("Local validation gate")
    print("Python: {}".format(sys.version.split()[0]))

    for name, args in CHECKS:
        command = [sys.executable] + args
        shown = " ".join(command)
        print("\n[RUN ] {} — {}".format(name, shown), flush=True)
        begin = time.monotonic()
        try:
            result = subprocess.run(
                command,
                cwd=str(ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
            output = result.stdout or ""
            code = result.returncode
        except OSError as exc:
            output = "Could not start check: {}\n".format(exc)
            code = 127
        elapsed = round(time.monotonic() - begin, 3)
        (out / (name + ".log")).write_text(output, encoding="utf-8")
        if output:
            print(output, end="" if output.endswith("\n") else "\n")
        status = "PASS" if code == 0 else "FAIL"
        print("[{}] {} ({:.3f}s)".format(status, name, elapsed), flush=True)
        results.append({
            "name": name,
            "command": shown,
            "exit_code": code,
            "elapsed_seconds": elapsed,
            "status": status,
            "log": name + ".log",
        })

    failed = [item for item in results if item["exit_code"] != 0]
    summary = {
        "started_at": started,
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "python": sys.version,
        "revision": revision(),
        "checks": results,
        "passed": len(results) - len(failed),
        "failed": len(failed),
        "result": "FAIL" if failed else "PASS",
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print("\nResult: {} ({} passed, {} failed)".format(
        summary["result"], summary["passed"], summary["failed"]
    ))
    print("Evidence: {}".format(out.relative_to(ROOT)))
    if failed:
        print("Failed checks: {}".format(", ".join(item["name"] for item in failed)))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
