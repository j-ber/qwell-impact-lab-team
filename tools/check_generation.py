#!/usr/bin/env python3
"""Confirm the generator reproduces and repeats non-answer-key data files.

The generator runs in a disposable copy so this check never rewrites the user's
checkout. It runs twice with the active Python interpreter. Answer-key
directories are neither copied nor compared.
"""

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def ignore_copy(directory, names):
    ignored = {"__pycache__", ".DS_Store"}
    if "data" in Path(directory).parts:
        ignored.add("answer-keys")
    return [name for name in names if name in ignored or name.endswith(".pyc")]


def files_by_hash(folder: Path) -> dict:
    found = {}
    for path in folder.rglob("*"):
        if not path.is_file() or "answer-keys" in path.relative_to(folder).parts:
            continue
        rel = path.relative_to(folder).as_posix()
        found[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="qwell-data-generation-") as temp:
        work = Path(temp)
        expected = files_by_hash(ROOT / "data")
        shutil.copytree(ROOT / "data", work / "data", ignore=ignore_copy)
        shutil.copytree(ROOT / "tools", work / "tools", ignore=ignore_copy)
        command = [sys.executable, str(work / "tools" / "generate_data.py")]
        for run in (1, 2):
            result = subprocess.run(
                command, cwd=str(work), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, check=False,
            )
            if result.returncode:
                print("Data generation run {} failed in a disposable copy:".format(run))
                print("\n".join((result.stdout or "").splitlines()[-30:]))
                return result.returncode or 1
            current = files_by_hash(work / "data")
            if run == 1:
                missing = sorted(set(expected) - set(current))
                extra = sorted(set(current) - set(expected))
                changed = sorted(path for path in set(expected) & set(current) if expected[path] != current[path])
                if missing or extra or changed:
                    print("Data generation does not reproduce the checked-in data:")
                    for label, paths in (("missing", missing), ("extra", extra), ("changed", changed)):
                        for path in paths[:30]:
                            print(" - {}: {}".format(label, path))
                    remainder = sum(max(0, len(paths) - 30) for paths in (missing, extra, changed))
                    if remainder:
                        print(" - ... and {} more difference(s)".format(remainder))
                    return 1
                first = current
                continue

        missing = sorted(set(first) - set(current))
        extra = sorted(set(current) - set(first))
        changed = sorted(path for path in set(first) & set(current) if first[path] != current[path])
        if missing or extra or changed:
            print("Repeated data generation produced different files:")
            for label, paths in (("missing", missing), ("extra", extra), ("changed", changed)):
                for path in paths[:30]:
                    print(" - {}: {}".format(label, path))
            remainder = sum(max(0, len(paths) - 30) for paths in (missing, extra, changed))
            if remainder:
                print(" - ... and {} more difference(s)".format(remainder))
            return 1

        print("Data generation check passed ({} files reproduced twice; answer-key files excluded).".format(len(first)))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
