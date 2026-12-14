"""Synthetic tests for the stage-1 de-identifier. All names, numbers and sentences are invented.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from redact_au import load_recipe
from redact_au.au_patterns import validators as AUV
from redact_au.recipe import verify_pins
from redact_au.spans import Cand, merge, only_placeholders, word_stats
from redact_au.stage1 import au_candidates, load_au_patterns, spacy_ents, v1_order_for_resolve, v1_resolve

recipe, RSHA = load_recipe()
ROOT = Path(__file__).resolve().parents[1]


def run_note(r, text, client="", author=""):
    """Stage 1. Returns (out, spans)."""
    return r.stage1(text, client, author)


# ------------------------------------------------------------------------------ merging
def cand(s, e, ph, source, label="x", score=None, pri=0):
    return Cand(s, e, ph, source, label, score, pri)


def test_merge_tier_priority_row_name_over_au_over_v1():
    t = "0123456789" * 3
    spans, _ = merge(t, [("v1_row_name", [cand(0, 10, "[CLIENT]", "v1_row_name", pri=1)]),
                         ("au_pattern", [cand(5, 15, "[MEDICARE]", "au_pattern")]),
                         ("v1_rest", [cand(12, 20, "[LOCATION]", "v1_spacy_place", pri=4)])])
    got = [(s, e, ph, trim) for s, e, ph, src, lab, sc, trim in spans]
    assert got == [(0, 10, "[CLIENT]", 0), (10, 15, "[MEDICARE]", 1), (15, 20, "[LOCATION]", 1)]


def test_merge_dropped_when_fully_covered_and_pieces_without_letters_dropped():
    t = "ab  cd ef gh"
    spans, st = merge(t, [("v1_row_name", [cand(0, 6, "[CLIENT]", "v1_row_name", pri=1)]),
                          ("v1_rest", [cand(1, 5, "[PERSON]", "v1_spacy_person", pri=3), cand(4, 8, "[PERSON]", "v1_spacy_person", pri=3)])])
    assert st["v1_spacy_person:dropped_covered_by_higher_tier"] >= 1
    assert [(s, e) for s, e, *_ in spans] in ([(0, 6), (6, 8)], [(0, 6), (7, 8)])
    spans, _ = merge("abcd  ..  x", [("v1_row_name", [cand(0, 4, "[CLIENT]", "v1_row_name", pri=1)]),
                                     ("v1_rest", [cand(2, 8, "[PERSON]", "v1_spacy_person", pri=3)])])
    assert [(s, e) for s, e, *_ in spans] == [(0, 4)]


def test_merge_within_tier_v1_rule_longer_first_then_drop_overlaps():
    rest = [cand(0, 4, "[A]", "v1_regex", pri=0), cand(2, 9, "[B]", "v1_regex", pri=0), cand(5, 9, "[C]", "v1_spacy_place", pri=4)]
    spans, _ = merge("abcdefghij", [("v1_rest", rest)])
    assert [(s, e, ph) for s, e, ph, *_ in spans] == [(2, 9, "[B]")]


def test_stage1_offsets_are_on_the_original_text(redactor):
    t = "Jane Citizen lives at 12 Smith Street. Rang 0412 345 678."
    out, spans = run_note(redactor, t, client="Jane Citizen")
    assert all(0 <= x[0] < x[1] <= len(t) for x in spans)
    assert "[CLIENT]" in out and "[PHONE]" in out and "Citizen" not in out and "0412" not in out


# ------------------------------------------------------------------------------ v1 fidelity
V1_CASES = [("Jane Citizen was seen by Alex Rowan at 12 Smith Street Perth. Call 0412 345 678 or email a.b@example.org.", "Jane Citizen", "Alex Rowan"),
            ("Priya went to see Dr Sam Kowalczyk, her daughter Tom Iwanski visited. ID 12345678 and AB-123456.", "Priya Nowak", "Alex Rowan"),
            ("will went to the hill with Will and Hill; Mrs Jane Citizen was fine", "Jane Citizen", "Sam Kowalczyk"),
            ("Nothing to see here at all", "", ""), ("N/A", "Jane Citizen", "Alex Rowan"), ("Sydney NSW 2000 and Melbourne", "Tom Iwanski", "Alex Rowan")]


@pytest.mark.parametrize("t,cl,au", V1_CASES)
def test_v1_candidates_with_v1_rule_equal_Deidentifier_spans(redactor, t, cl, au):
    d, v1 = redactor.dei, redactor.v1
    doc = d.nlp(t)
    own, rest = v1.candidates(t, cl, au, spacy_ents(doc))
    assert v1_resolve(v1_order_for_resolve(own, rest)) == d.spans(t, cl, au, doc)


# ------------------------------------------------------------------------------ NA text, line breaks
@pytest.mark.parametrize("t", ["NA", "N/A", "n/a", "NA ", "#NAME?", "", "   "])
def test_NA_and_blank_text_is_retained(redactor, t):
    out, final = run_note(redactor, t, client="Jane Citizen", author="Alex Rowan")
    assert out == t and final == []


def test_name_before_line_break_is_redacted(redactor):
    out, *_ = run_note(redactor, "Spoke with Jane\nShe was well.", client="Jane Citizen")
    assert "Jane" not in out and "[CLIENT]" in out and out.endswith("She was well.")
    out, *_ = run_note(redactor, "Jane\nwent home", client="Jane Citizen")
    assert out.startswith("[CLIENT]\nwent")


# ------------------------------------------------------------------------------ determinism
DET_TEXT = "Mr Tom Iwanski, 45 High Street Perth WA 6000, ph 08 9321 1234; seen by Alex Rowan and MA; DOB 01/02/1950. Medicare 1234 56789 1."


def test_repeat_gives_identical_output_and_spans(redactor):
    a = run_note(redactor, DET_TEXT, client="Tom Iwanski", author="Alex Rowan")
    b = run_note(redactor, DET_TEXT, client="Tom Iwanski", author="Alex Rowan")
    assert a == b


def test_same_output_under_different_hash_seeds(redactor):
    code = ("import hashlib, sys; sys.path.insert(0, %r); import conftest as K; from redact_au import Redactor\n"
            "r = Redactor(clients=K.CLIENTS, staff=K.STAFF, corpus=K.CORPUS)\n"
            "t='Mr Tom Iwanski of 45 High Street Perth WA 6000 rang 08 9321 1234, seen by Alex Rowan and Sam Kowalczyk; her daughter Priya Nowak.'\n"
            "o=r.redact(t, client='Tom Iwanski', author='Alex Rowan')\n"
            "print(hashlib.sha256(repr((o.text, o.spans)).encode()).hexdigest())\n" % str(Path(__file__).parent))
    outs = set()
    for seed in ("0", "1", "12345"):
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED=seed))
        assert r.returncode == 0, r.stderr[-300:]
        outs.add(r.stdout.strip().splitlines()[-1])
    assert len(outs) == 1


# ------------------------------------------------------------------------------ Australian patterns
def _valid(fn, start):
    for i in range(start, start + 5000):
        if fn(f"{i:09d}"):
            return f"{i:09d}"
    raise AssertionError("no valid number")


def test_tfn_and_acn_only_with_label():
    tfn, acn = _valid(AUV.tfn_ok, 123456782), _valid(AUV.acn_ok, 123456782)
    pats = load_au_patterns(recipe)
    for num, label, pid in ((tfn, "TFN", "tfn"), (acn, "ACN", "acn")):
        assert [c for c in au_candidates(f"Reference {num} noted.", pats) if c.label == pid] == []
        spans = [c for c in au_candidates(f"{label}: {num} noted.", pats) if c.label == pid]
        assert len(spans) == 1 and spans[0].placeholder == "[IDENTIFIER]"
    assert len([c for c in au_candidates(f"Tax file number is {tfn}", pats) if c.label == "tfn"]) == 1


def test_au_patterns_keep_their_own_placeholders(redactor):
    pats = {p.id: p.d["placeholder"] for p in load_au_patterns(recipe)}
    assert pats["medicare_card"] == "[MEDICARE]" and pats["po_box"] == "[ADDRESS]" and pats["abn"] == "[IDENTIFIER]"
    assert len(pats) == 34
    out, *_ = run_note(redactor, "PO Box 123 and phone 0412 345 678")
    assert "[ADDRESS]" in out and "[PHONE]" in out


# ------------------------------------------------------------------------------ recipe
def test_recipe_pins_hold():
    assert set(verify_pins(recipe)) == {"au_patterns/au_id_patterns.json", "au_patterns/engine.py", "au_patterns/validators.py"}


# ------------------------------------------------------------------------------ helpers and API
def test_words_and_placeholder_only_helpers():
    ws = word_stats("Jane  Citizen went\nhome", [(0, 12, "[CLIENT]", "v1_row_name", "x", None, 0), (13, 17, "[PERSON]", "v1_spacy_person", "PERSON", None, 0)])
    assert ws["words"] == 4 and ws["removed"] == 3 and ws["only_v1_rest"] == 1 and ws["only_v1_row_name"] == 2
    assert only_placeholders("[CLIENT] [PHONE]") and not only_placeholders("[CLIENT] home") and not only_placeholders("")


def test_redact_many_matches_redact(redactor):
    texts = ["Jane Citizen rang 0412 345 678", "   ", "Seen by Alex Rowan"]
    res = redactor.redact_many(texts, ["Jane Citizen", "", ""], ["Alex Rowan"] * 3)
    assert [r.text for r in res] == ["[CLIENT] rang [PHONE]", "   ", "Seen by [STAFF]"]
    assert [redactor.redact(t, c, "Alex Rowan").text for t, c in zip(texts, ["Jane Citizen", "", ""])] == [r.text for r in res]


def test_fingerprint_has_no_names(redactor):
    fp = json.dumps(redactor.fingerprint())
    assert "Citizen" not in fp and "Rowan" not in fp and len(redactor.fingerprint()["stage1_sha256"]) == 64
