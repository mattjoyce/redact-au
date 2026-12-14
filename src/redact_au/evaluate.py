"""Recall evaluation against hand-annotated texts.

Gold file (JSONL), one note per line:
    {"id": ..., "text": ..., "client": optional, "author": optional,
     "identifiers": [{"start": 0, "end": 12, "type": "NAME_CLIENT"}, ...]}
`type` is any category label the annotators use (e.g. NAME, PHONE). Offsets are half-open, on `text`.

Scoring, per gold identifier (letters and digits only; spaces and punctuation inside it do not count):
    caught   every letter/digit is inside a redaction span
    partial  some are, some are not (part of the identifier is left in the text)
    missed   none are
Recall = caught / total, with a 95% Wilson interval. "partial" counts as a failure for recall.
Over-redaction: redaction spans that touch no gold identifier, by placeholder (precision of what was removed).

Privacy: the report holds counts, rates and digests only, never text or identifier values.
"""
import math
from collections import Counter, defaultdict

from .recipe import sha256_text


def wilson(k, n, z=1.96):
    """95% Wilson score interval for k successes out of n. (None, None) when n == 0."""
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)


def score_note(text, identifiers, spans):
    """Returns (Counter keyed (type, status), Counter of false-positive spans by placeholder, spans touching gold)."""
    covered = bytearray(len(text))
    for s, e, *_ in spans:
        covered[s:e] = b"\x01" * (e - s)
    res = Counter()
    for g in identifiers:
        s, e, t = int(g["start"]), int(g["end"]), g["type"]
        if not (0 <= s < e <= len(text)):
            raise ValueError("gold identifier offsets outside the text")
        chars = [i for i in range(s, e) if text[i].isalnum()]
        if not chars:
            continue
        n = sum(covered[i] for i in chars)
        res[(t, "caught" if n == len(chars) else "partial" if n else "missed")] += 1
    fp, hit = Counter(), 0
    for s, e, ph, *_ in spans:
        if any(s < int(g["end"]) and int(g["start"]) < e for g in identifiers):
            hit += 1
        else:
            fp[ph] += 1
    return res, fp, hit


def evaluate(redactor, rows, n_process=1):
    """rows: gold notes (dicts as above). Returns the report dict (counts only)."""
    rows = list(rows)
    texts = [r.get("text") or "" for r in rows]
    results = redactor.redact_many(texts, [r.get("client") or "" for r in rows], [r.get("author") or "" for r in rows],
                                   n_process=n_process)
    by = defaultdict(Counter)
    fp_total, spans_total, spans_hit = Counter(), 0, 0
    for row, text, res in zip(rows, texts, results):
        c, fp, hit = score_note(text, row.get("identifiers", []), res.spans)
        for (t, status), n in c.items():
            by[t][status] += n
        fp_total.update(fp)
        spans_total += len(res.spans)
        spans_hit += hit

    def summary(c):
        n = c["caught"] + c["partial"] + c["missed"]
        lo, hi = wilson(c["caught"], n)
        return {"total": n, "caught": c["caught"], "partial": c["partial"], "missed": c["missed"],
                "recall": round(c["caught"] / n, 4) if n else None, "recall_95ci": [lo, hi]}

    overall = Counter()
    for c in by.values():
        overall.update(c)
    return {
        "schema": "redact_au.evaluation/1",
        "notes": len(rows),
        "gold_sha256": sha256_text("\n".join(sha256_text(t) for t in texts)),
        "recipe_version": redactor.recipe.get("recipe_version"),
        "recipe_sha256": redactor.recipe_sha,
        "stage1_sha256": redactor.fingerprint()["stage1_sha256"],
        "overall": summary(overall),
        "by_type": {t: summary(c) for t, c in sorted(by.items())},
        "redaction_spans": spans_total,
        "spans_touching_an_identifier": spans_hit,
        "over_redaction_by_placeholder": dict(sorted(fp_total.items())),
    }
