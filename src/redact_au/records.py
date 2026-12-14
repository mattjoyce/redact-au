"""Run records and sidecar retention.

Run record: one JSON file per command run, written with permissions 600 and never overwritten. It holds what ran (tool and
recipe versions, stage-1 fingerprint), when, by which operating-system user, digests of the input and output files, and
counts. It never holds text, names or identifier values, so it can be kept as an audit trail.

Sidecar retention: every sidecar row carries created_utc and retain_until. `restore` refuses expired rows, and
`redact-au purge-sidecars` deletes sidecar files whose rows have all expired.
"""
import datetime as dt
import getpass
import hashlib
import json
import os
import platform

from . import __version__

RECORD_SCHEMA = "redact_au.run_record/1"


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def iso(t):
    return t.isoformat().replace("+00:00", "Z")


def parse_iso(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run_record(command, started, redactor=None, inputs=None, outputs=None, counts=None, settings=None):
    """inputs/outputs: {role: path}. Paths are recorded as given, with their SHA-256."""
    rec = {"schema": RECORD_SCHEMA, "command": command, "tool": "redact-au", "tool_version": __version__,
           "started_utc": iso(started), "finished_utc": iso(utc_now()), "operator": getpass.getuser(),
           "host": platform.node()}
    if redactor is not None:
        fp = redactor.fingerprint()
        rec.update({"recipe_version": redactor.recipe.get("recipe_version"), "recipe_sha256": redactor.recipe_sha,
                    "stage1_sha256": fp["stage1_sha256"], "names": fp["names"], "spacy": fp["spacy"]})
    rec["inputs"] = {k: {"path": str(p), "sha256": file_sha256(p)} for k, p in (inputs or {}).items()}
    rec["outputs"] = {k: {"path": str(p), "sha256": file_sha256(p)} for k, p in (outputs or {}).items()}
    rec["settings"] = settings or {}
    rec["counts"] = counts or {}
    return rec


def write_record(path, rec):
    """Write once: refuses to overwrite an existing record."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1, ensure_ascii=False)
        f.write("\n")


def check_separate(body_path, sidecar_path):
    """Sidecar (re-identification key) and body must be in different folders."""
    b = os.path.dirname(os.path.realpath(body_path))
    s = os.path.dirname(os.path.realpath(sidecar_path))
    if b == s:
        raise SystemExit("the sidecar must be written to a different folder from the body (it is the re-identification key)")


def retention_fields(retain_days, now=None):
    now = now or utc_now()
    return {"created_utc": iso(now), "retain_until": iso(now + dt.timedelta(days=retain_days))}


def expired(row, now=None):
    return parse_iso(row["retain_until"]) <= (now or utc_now())
