"""Tokenise / restore. All names and numbers are invented."""
import os
import json
import subprocess
import sys

import pytest

from redact_au.reversible import restore, tokenise

NOTE = ("Mr Jane Citizen rang 0412 345 678. Jane's daughter Priya visited 12 Smith Street Perth WA 6000. "
        "Alex Rowan called Jane Citizen back; PO Box 123.")


def test_roundtrip_is_exact_and_values_leave_the_body(redactor):
    body, sc = tokenise(redactor, NOTE, client="Jane Citizen", author="Alex Rowan")
    for v in ("Citizen", "0412", "Priya", "Smith Street", "Rowan", "PO Box"):
        assert v not in body
    assert body.startswith("Mr [CLIENT_1] rang [PHONE_1].") and body.count("[CLIENT_1]") == 2
    out, rep = restore(body, sc)
    assert out == NOTE and rep["exact_roundtrip"] and not rep["missing"] and not rep["unknown"]


def test_same_value_same_token_different_values_numbered(redactor):
    body, sc = tokenise(redactor, "Rang 0412 345 678, then 0412 345 678 again, then 0499 888 777.")
    assert body == "Rang [PHONE_1], then [PHONE_1] again, then [PHONE_2]."
    assert sc["values"]["[PHONE_2]"]["value"] == "0499 888 777"


def test_restore_after_restructuring_reports_problems(redactor):
    body, sc = tokenise(redactor, NOTE, client="Jane Citizen", author="Alex Rowan")
    ai = "Client: [client_1]\nContact: [ PHONE_1 ]\nVisitor: [DAUGHTER_1] (with [PERSON_7])"
    out, rep = restore(ai, sc)
    assert out == "Client: Jane Citizen\nContact: 0412 345 678\nVisitor: Priya (with [PERSON_7])"
    assert rep["unknown"] == ["[PERSON_7]"] and "[STAFF_1]" in rep["missing"] and rep["loose_matches"] == 2
    assert "[CLIENT_1]" in rep["fewer_than_original"] and not rep["exact_roundtrip"]
    with pytest.raises(ValueError):
        restore(ai, sc, strict=True)


def test_blank_and_token_like_text(redactor):
    assert tokenise(redactor, "   ")[0] == "   "
    with pytest.raises(ValueError):
        tokenise(redactor, "already has [CLIENT_1] in it")


def test_cli_roundtrip(tmp_path):
    pytest.importorskip("spacy")
    notes = tmp_path / "notes.jsonl"
    rows = [{"id": "a", "text": NOTE, "client": "Jane Citizen", "author": "Alex Rowan"}, {"id": "b", "text": "N/A"}]
    notes.write_text("".join(json.dumps(r) + "\n" for r in rows))
    run = lambda *a: subprocess.run([sys.executable, "-m", "redact_au.cli", *a], capture_output=True, text=True, cwd=tmp_path)
    (tmp_path / "keys").mkdir()
    r = run("tokenise", str(notes), "--body", "body.jsonl", "--sidecar", "keys/side.jsonl", "--retain-days", "30")
    assert r.returncode == 0, r.stderr[-500:]
    assert oct(os.stat(tmp_path / "keys/side.jsonl").st_mode & 0o777) == "0o600"
    assert "Citizen" not in (tmp_path / "body.jsonl").read_text()
    r = run("restore", "body.jsonl", "--sidecar", "keys/side.jsonl", "--out", "back.jsonl")
    assert r.returncode == 0, r.stderr[-500:]
    back = [json.loads(l) for l in (tmp_path / "back.jsonl").read_text().splitlines()]
    assert [b["text"] for b in back] == [NOTE, "N/A"] and all(b["report"]["exact_roundtrip"] for b in back)
