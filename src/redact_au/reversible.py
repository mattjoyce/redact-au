"""Reversible de-identification: a tokenised body for a downstream step (e.g. an AI model), and a values sidecar kept locally, to put the values back afterwards.

    from redact_au import Redactor
    from redact_au.reversible import tokenise, restore

    body, sidecar = tokenise(redactor, text, client="Jane Citizen", author="Alex Rowan")
    # body:    "[CLIENT_1] rang [PHONE_1] ..."      -> safe(r) to send to the AI
    # sidecar: {"values": {"[CLIENT_1]": {"type": "CLIENT", "value": "Jane Citizen", ...}}, "occurrences": [...]}  -> KEEP LOCAL
    restructured = call_ai(body)
    text_back, report = restore(restructured, sidecar)

Rules:
  - Spans come from Redactor stage 1. They are on the original text, do not overlap, and each is replaced by a token [TYPE_n]. TYPE is the placeholder name ([CLIENT] ->
    CLIENT, [MEDICARE] -> MEDICARE). n counts distinct values of that type in order of first appearance. One exact value gets
    one token everywhere in the text, so the AI can see that two mentions are the same thing.
  - No v1 tidy-ups: "Mr Jane Citizen" becomes "Mr [CLIENT_1]", so restore(body, sidecar) == text exactly.
  - The sidecar contains the identifiers. Never send it to the AI; store it like the original note.
  - restore() accepts tokens the AI changed in case or spacing ([client_1], [ CLIENT_1 ]), and reports tokens that are missing
    (dropped by the AI), repeated, or unknown (not in the sidecar, so possibly made up).
"""
import re
from collections import Counter

from .recipe import sha256_text

SCHEMA = "redact_au.sidecar/1"
TOKEN_RE = re.compile(r"\[([A-Z][A-Z0-9_]*?)_(\d+)\]")
LOOSE_TOKEN_RE = re.compile(r"\[\s*([A-Za-z][A-Za-z0-9_]*?)\s*_\s*(\d+)\s*\]")


def _ptype(placeholder):
    return placeholder.strip("[]").replace(" ", "_").replace("/", "_").replace("-", "_").upper() or "REDACTED"


def spans_for(redactor, text, client="", author="", ents=None):
    """Final non-overlapping spans on `text`: (start, end, placeholder, source, label, score, trimmed)."""
    if text.strip() == "":
        return []
    return list(redactor.stage1(text, client, author, ents)[1])


def tokenise(redactor, text, client="", author="", ents=None):
    """Returns (body, sidecar)."""
    if TOKEN_RE.search(text) or LOOSE_TOKEN_RE.search(text):
        raise ValueError("text already contains something that looks like a token ([TYPE_n]); it could not be restored safely")
    spans = spans_for(redactor, text, client, author, ents)
    ids, counter, values, occ, out, pos = {}, Counter(), {}, [], [], 0
    for s, e, ph, src, lab, sc, _tr in spans:
        value, t = text[s:e], _ptype(ph)
        key = (t, value)
        if key not in ids:
            counter[t] += 1
            ids[key] = f"[{t}_{counter[t]}]"
            values[ids[key]] = {"type": t, "value": value, "sources": []}
        tok = ids[key]
        if src not in values[tok]["sources"]:
            values[tok]["sources"].append(src)
        occ.append({"token": tok, "start": s, "end": e, "source": src, "label": lab, "score": sc})
        out.append(text[pos:s]); out.append(tok)
        pos = e
    out.append(text[pos:])
    body = "".join(out)
    sidecar = {"schema": SCHEMA, "text_sha256": sha256_text(text), "body_sha256": sha256_text(body),
               "recipe_sha256": redactor.recipe_sha, "stage1_sha256": redactor.fingerprint()["stage1_sha256"],
               "values": values, "occurrences": occ}
    return body, sidecar


def restore(text, sidecar, strict=False):
    """Put the values back. Returns (restored text, report). strict: raise ValueError if anything is unknown or missing."""
    values = sidecar["values"]
    canon = {k.upper(): k for k in values}
    seen, unknown, loose = Counter(), Counter(), 0

    def sub(m):
        nonlocal loose
        tok = f"[{m.group(1).upper()}_{m.group(2)}]"
        if tok in canon:
            seen[canon[tok]] += 1
            loose += m.group(0) != canon[tok]
            return values[canon[tok]]["value"]
        unknown[m.group(0)] += 1
        return m.group(0)

    out = LOOSE_TOKEN_RE.sub(sub, text)
    expected = Counter(o["token"] for o in sidecar["occurrences"])
    report = {"restored": sum(seen.values()), "tokens_known": len(values),
              "missing": sorted(t for t in values if not seen[t]),
              "fewer_than_original": sorted(t for t in values if 0 < seen[t] < expected[t]),
              "more_than_original": sorted(t for t in values if seen[t] > expected[t]),
              "unknown": sorted(unknown), "loose_matches": loose,
              "exact_roundtrip": sha256_text(text) == sidecar["body_sha256"] and sha256_text(out) == sidecar["text_sha256"]}
    if strict and (report["missing"] or report["unknown"]):
        raise ValueError(f"restore: {len(report['missing'])} tokens missing, {len(report['unknown'])} unknown")
    return out, report
