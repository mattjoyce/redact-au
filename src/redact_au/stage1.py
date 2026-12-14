"""Stage 1 (local): v1 rule engine + Australian identifier patterns, merged by tier, then the v1 tidy-ups.

Candidate generation repeats the body of v1.Deidentifier.spans() line for line, but keeps each candidate's source and v1
priority so the merge can order detectors differently. v1_resolve(v1_order_for_resolve(...)) equals Deidentifier.spans()
exactly (tests/test_redact_au.py). Row-owned name regexes are cached per name.

Privacy: no text is printed or stored here.
"""
import time

from . import v1 as D
from .au_patterns import engine as au_engine
from .spans import Cand, merge

ENT_KINDS = ("PERSON", "GPE", "LOC", "FAC")


def build_deidentifier(clients, staff, corpus, nlp=None):
    return D.Deidentifier(set(clients), set(staff), corpus, nlp=nlp)


class V1:
    def __init__(self, dei):
        self.dei = dei
        self._cache = {}

    def row_res(self, name, min_len):
        k = (name, min_len)
        if k not in self._cache:
            self._cache[k] = self.dei._row_res(name, min_len)
        return self._cache[k]

    def candidates(self, text, client, author, ents):
        """ents: list of (label, start, end) from spaCy (labels PERSON, GPE, LOC, FAC only).
        Returns (row_owned, rest): lists of Cand, v1 priorities kept in .pri."""
        dei = self.dei
        rest, own = [], []
        for i, (rx, lab) in enumerate(D.REGEXES):
            for m in rx.finditer(text):
                rest.append(Cand(m.start(), m.end(), lab, "v1_regex", f"regex_{i}", None, 0))
        ci, cc = self.row_res(client, 2)
        ai, ac = self.row_res(author, 3)
        for rx, lab, pri, need_cap, src, sub in [(ci, "[CLIENT]", 1, False, "v1_row_name", "client_anycase"),
                                                 (cc, "[CLIENT]", 1, False, "v1_row_name", "client_cased"),
                                                 (ai, "[STAFF]", 1, False, "v1_row_name", "author_anycase"),
                                                 (ac, "[STAFF]", 1, False, "v1_row_name", "author_cased"),
                                                 (dei.staff_re, "[STAFF]", 2, True, "v1_global_name", "staff_list"),
                                                 (dei.other_re, None, 2, True, "v1_global_name", "other_list")]:
            if rx is None:
                continue
            for m in rx.finditer(text):
                if need_cap and not m.group(0)[0].isupper():
                    continue
                l = lab or f"[{dei._role_before(text, m.start()) or 'PERSON'}]"
                (own if src == "v1_row_name" else rest).append(Cand(m.start(), m.end(), l, src, sub, None, pri))
        for kind, s, e in ents:
            if kind == "PERSON" and text[s:e][:1].isupper():
                role = dei._role_before(text, s)
                rest.append(Cand(s, e, f"[{role or 'PERSON'}]", "v1_spacy_person", "PERSON", None, 3))
            elif kind in ("GPE", "LOC", "FAC") and text[s:e][:1].isupper():
                rest.append(Cand(s, e, "[LOCATION]", "v1_spacy_place", kind, None, 4))
        return own, rest


def v1_resolve(cands):
    """v1's own rule (Deidentifier.spans): sort by (priority, longer first), keep non-overlapping. Returns v1's list of
    (start, end, placeholder, priority), sorted."""
    found = sorted(cands, key=lambda c: (c.pri, -(c.e - c.s)))
    taken, keep = [], []
    for c in found:
        if any(c.s < e and b < c.e for b, e in taken):
            continue
        taken.append((c.s, c.e))
        keep.append((c.s, c.e, c.placeholder, c.pri))
    return sorted(keep)


def spacy_ents(doc):
    return [(e.label_, e.start_char, e.end_char) for e in doc.ents if e.label_ in ENT_KINDS]


def v1_order_for_resolve(own, rest):
    """Candidates in the order Deidentifier.spans() appends them (regexes, then the six name regexes, then spaCy), so the
    stable sort in v1_resolve matches v1 exactly."""
    allc = own + rest
    order = {"v1_regex": 0, "v1_row_name": 1, "v1_global_name": 1, "v1_spacy_person": 2, "v1_spacy_place": 2}
    sub_order = {"client_anycase": 0, "client_cased": 1, "author_anycase": 2, "author_cased": 3, "staff_list": 4, "other_list": 5}
    return sorted(allc, key=lambda c: (order[c.source], sub_order.get(c.label, 0)))


def tidy(text, spans):
    """Deidentifier.apply (v1 text rebuild and tidy-ups). It uses no instance state, so no spaCy model is needed."""
    return D.Deidentifier.apply(None, text, [(s, e, ph, 0) for s, e, ph, *_ in spans])


# ----------------------------------------------------------------------------- Australian patterns
def load_au_patterns(recipe):
    """All patterns of au_patterns/au_id_patterns.json, with the recipe's context_overrides applied."""
    doc, _ = au_engine.load_patterns()
    ov = recipe["au_patterns"]["context_overrides"]
    pats = []
    for d in doc["patterns"]:
        if d["id"] in ov:
            o = {k: v for k, v in ov[d["id"]].items() if k != "reason"}
            d = dict(d, **o)
        pats.append(au_engine.Pattern(d))
    return pats


def au_candidates(text, patterns):
    out = []
    for p in patterns:
        for s, e in p.spans(text):
            out.append(Cand(s, e, p.d["placeholder"], "au_pattern", p.id, None, 0))
    return out


# ----------------------------------------------------------------------------- assembly
def assemble_stage1(v1, text, client, author, ents, au_patterns, timers=None, initials=None):
    """text -> (stage1_text, final stage-1 spans on `text` offsets, (baseline_spans, plus_au_spans)).
    baseline = v1 detectors only (under the v2 tier order), plus_au = baseline with the Australian patterns.
    initials: optional redact_au.initials.RowInitials; its candidates join the v1_row_name tier."""
    pc = time.perf_counter
    t0 = pc()
    own, rest = v1.candidates(text, client, author, ents)
    if initials is not None:
        own = own + initials.candidates(text, client, author)
    t1 = pc()
    au = au_candidates(text, au_patterns)
    t2 = pc()
    base, _ = merge(text, [("v1_row_name", own), ("v1_rest", rest)])
    final, _ = merge(text, [("v1_row_name", own), ("au_pattern", au), ("v1_rest", rest)])
    out = tidy(text, final)
    t3 = pc()
    if timers is not None:
        timers["v1_rules"] += t1 - t0
        timers["au_patterns"] += t2 - t1
        timers["merge_and_tidy"] += t3 - t2
    return out, final, (base, final)
