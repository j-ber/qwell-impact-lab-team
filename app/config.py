"""Paths and keys for the Track 1 prototype. Standard library only.

Every local store lives under .local/ (git-ignored). Keys come from the
environment; a dev key is generated once on this machine if none is set.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_DIR = Path(os.environ.get("QWELL_LOCAL_DIR", ROOT / ".local"))
VAULT_DB = LOCAL_DIR / "vault.db"
OPS_DB = LOCAL_DIR / "ops.db"

DATA = ROOT / "data"
SIGNUPS_CSV = DATA / "org-ops" / "volunteer-journey" / "signups.csv"
DONORS_CSV = DATA / "fundraising" / "donors.csv"
ALEX_PROFILE = DATA / "story" / "alex_profile.json"


def ensure_local_dir(path: Path = LOCAL_DIR) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def dedupe_key(local_dir: Path | None = None) -> bytes:
    """HMAC key for contact-route hashes.

    Set QWELL_DEDUPE_KEY in production. Without it, a random dev key is
    created once in .local/dedupe.key (mode 600) so hashes stay stable
    between runs on this machine.
    """
    env = os.environ.get("QWELL_DEDUPE_KEY")
    if env:
        return env.encode()
    key_file = ensure_local_dir(local_dir or LOCAL_DIR) / "dedupe.key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
        os.chmod(key_file, 0o600)
    return key_file.read_text().strip().encode()
