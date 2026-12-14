"""Evaluation, run records, sidecar separation and retention. All names and numbers are invented."""
import datetime as dt
import json
import os
import subprocess
import sys

import pytest

from redact_au.evaluate import score_note, wilson
from redact_au.records import expired, retention_fields

NOTE = "Jane Citizen rang 0412 345 678. Signed AR."
SECRETS = ("Jane", "Citizen", "0412", "Rowan", "Alex")


def gold_rows():
    t = NOTE
    return [{"id": "g1", "text": t, "client": "Jane Citizen", "author": "Alex Rowan",
             "identifiers": [{"start": 0, "end": 12, "type": "NAME_CLIENT"},
                             {"start": t.index("0412"), "end": t.index("0412") + 12, "type": "PHONE"},
                             {"start": t.index("AR"), "end": t.index("AR") + 2, "type": "INITIALS"}]},
            {"id": "g2", "text": "Visited by her friend tilly moss today.", "client": "", "author": "",
             "identifiers": [{"start": 22, "end": 32, "type": "NAME_OTHER"}]}]


def run(cwd, *args):
    return subprocess.run([sys.executable, "-m", "redact_au.cli", *args], capture_output=True, text=True, cwd=cwd)


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


# ------------------------------------------------------------------------------ scoring
def test_score_note_caught_partial_missed_and_over_redaction():
    text = "Ann Lee 0412 x"
    gold = [{"start": 0, "end": 7, "type": "N"}, {"start": 8, "end": 12, "type": "P"}, {"start": 13, "end": 14, "type": "X"}]
    spans = [(0, 3, "[PERSON]"), (8, 12, "[PHONE]")]
    c, fp, hit = score_note(text, gold, spans)
    assert c[("N", "partial")] == 1 and c[("P", "caught")] == 1 and c[("X", "missed")] == 1
    assert fp == {} and hit == 2
    c, fp, _ = score_note("ab cd", [], [(0, 2, "[PERSON]")])
    assert fp == {"[PERSON]": 1}


def test_wilson_interval():
    assert wilson(0, 0) == (None, None)
    lo, hi = wilson(95, 100)
    assert 0.88 < lo < 0.9 and 0.97 < hi < 0.99


def test_evaluate_report_counts_and_no_text(redactor):
    from redact_au.evaluate import evaluate
    rep = evaluate(redactor, gold_rows())
    assert rep["by_type"]["NAME_CLIENT"]["caught"] == 1 and rep["by_type"]["PHONE"]["caught"] == 1
    assert rep["by_type"]["INITIALS"]["caught"] == 1
    assert rep["by_type"]["NAME_OTHER"]["missed"] == 1          # lowercase name not on any list: a known gap
    assert rep["overall"]["total"] == 4 and rep["overall"]["recall"] == 0.75
    dump = json.dumps(rep)
    assert not any(s in dump for s in SECRETS + ("tilly", "moss"))


# ------------------------------------------------------------------------------ retention
def test_retention_fields_and_expiry():
    now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    f = retention_fields(30, now)
    assert f["created_utc"] == "2026-01-01T00:00:00Z" and f["retain_until"] == "2026-01-31T00:00:00Z"
    assert not expired(f, now + dt.timedelta(days=29)) and expired(f, now + dt.timedelta(days=30))


# ------------------------------------------------------------------------------ command line
def test_cli_redact_with_record_has_no_text(tmp_path):
    pytest.importorskip("spacy")
    write_jsonl(tmp_path / "notes.jsonl", [{"id": "a", "text": NOTE, "client": "Jane Citizen", "author": "Alex Rowan"}])
    r = run(tmp_path, "redact", "notes.jsonl", "--out", "out.jsonl", "--record", "run.json")
    assert r.returncode == 0, r.stderr[-500:]
    out = json.loads((tmp_path / "out.jsonl").read_text())
    assert out["text"] == "[CLIENT] rang [PHONE]. Signed [STAFF]."
    rec_text = (tmp_path / "run.json").read_text()
    rec = json.loads(rec_text)
    assert rec["schema"] == "redact_au.run_record/1" and rec["command"] == "redact"
    assert rec["counts"]["redactions"] == 3 and rec["inputs"]["notes"]["sha256"] and rec["outputs"]["redacted"]["sha256"]
    assert oct(os.stat(tmp_path / "run.json").st_mode & 0o777) == "0o600"
    assert not any(s in rec_text for s in SECRETS) and not any(s in r.stdout for s in SECRETS)
    r = run(tmp_path, "redact", "notes.jsonl", "--out", "out2.jsonl", "--record", "run.json")
    assert r.returncode != 0 and "never overwritten" in r.stderr


def test_cli_tokenise_requires_separate_folder_and_retention(tmp_path):
    pytest.importorskip("spacy")
    write_jsonl(tmp_path / "notes.jsonl", [{"id": "a", "text": NOTE}])
    r = run(tmp_path, "tokenise", "notes.jsonl", "--body", "body.jsonl", "--sidecar", "side.jsonl", "--retain-days", "7")
    assert r.returncode != 0 and "different folder" in r.stderr
    r = run(tmp_path, "tokenise", "notes.jsonl", "--body", "body.jsonl", "--sidecar", "side.jsonl")
    assert r.returncode != 0 and "--retain-days" in r.stderr


def test_cli_restore_refuses_expired_and_purge_deletes(tmp_path):
    pytest.importorskip("spacy")
    (tmp_path / "keys").mkdir()
    write_jsonl(tmp_path / "notes.jsonl", [{"id": "a", "text": NOTE, "client": "Jane Citizen"}])
    r = run(tmp_path, "tokenise", "notes.jsonl", "--body", "body.jsonl", "--sidecar", "keys/s.jsonl", "--retain-days", "1",
            "--record", "tok.json")
    assert r.returncode == 0, r.stderr[-500:]
    assert json.loads((tmp_path / "tok.json").read_text())["settings"]["retain_days"] == 1
    r = run(tmp_path, "purge-sidecars", "keys/s.jsonl")
    assert json.loads(r.stdout) == {"kept_files": 1} and (tmp_path / "keys/s.jsonl").exists()
    rows = [json.loads(l) for l in (tmp_path / "keys/s.jsonl").read_text().splitlines()]
    for row in rows:
        row["retain_until"] = "2000-01-01T00:00:00Z"
    write_jsonl(tmp_path / "keys/s.jsonl", rows)
    r = run(tmp_path, "restore", "body.jsonl", "--sidecar", "keys/s.jsonl", "--out", "back.jsonl")
    assert r.returncode != 0 and "retention" in r.stderr
    r = run(tmp_path, "purge-sidecars", "keys/s.jsonl", "--dry-run")
    assert json.loads(r.stdout) == {"expired_files": 1} and (tmp_path / "keys/s.jsonl").exists()
    r = run(tmp_path, "purge-sidecars", "keys/s.jsonl")
    assert json.loads(r.stdout) == {"expired_files": 1, "deleted_files": 1} and not (tmp_path / "keys/s.jsonl").exists()


def test_cli_evaluate(tmp_path):
    pytest.importorskip("spacy")
    write_jsonl(tmp_path / "gold.jsonl", gold_rows())
    r = run(tmp_path, "evaluate", "gold.jsonl", "--report", "rep.json", "--record", "run.json")
    assert r.returncode == 0, r.stderr[-500:]
    rep = json.loads((tmp_path / "rep.json").read_text())
    assert rep["overall"]["recall"] == 0.75 and json.loads(r.stdout)["missed"] == 1
