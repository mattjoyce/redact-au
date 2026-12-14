"""Candidate spans, the tiered merge, and count-only statistics.

Definitions (exact):
  Cand      a candidate span: s, e (half-open offsets on the text it was found in), placeholder, source (detector),
            label (the detector's own label), score (always None in stage 1), pri (v1 priority, else 0).
  merge()   resolves candidates by tier (recipe "merge"); a lower tier overlapping a higher one is cut back.
  Span      what merge() returns: (start, end, placeholder, source, label, score, trimmed).

Privacy: functions return counts, offsets, labels and scores, never text.
"""
import re
from collections import Counter, namedtuple

Cand = namedtuple("Cand", "s e placeholder source label score pri")
PLACEHOLDER_ANY = re.compile(r"\[[A-Z][A-Z0-9_ /-]*\]")
WORD_CHAR = re.compile(r"\w")
WORD_RE = re.compile(r"\S+")
TIER_OF_SOURCE = {"v1_row_name": "v1_row_name", "au_pattern": "au_pattern"}


def is_word_char(ch):
    return bool(WORD_CHAR.match(ch))


def _subtract(s, e, covered):
    """Parts of [s, e) not inside the sorted, merged intervals `covered`."""
    pieces, pos = [], s
    for a, b in covered:
        if b <= pos:
            continue
        if a >= e:
            break
        if a > pos:
            pieces.append((pos, a))
        pos = max(pos, b)
        if pos >= e:
            break
    if pos < e:
        pieces.append((pos, e))
    return pieces


def _union(ivs):
    out = []
    for a, b in sorted(ivs):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def tier_sort_key(name):
    if name in ("v1_row_name", "v1_rest"):
        return lambda c: (c.pri, -(c.e - c.s))                      # stable: v1's own rule
    if name == "au_pattern":
        return lambda c: (-(c.e - c.s), c.s, c.label)
    raise ValueError(name)


def merge(text, tiers):
    """tiers: list of (tier_name, [Cand]) in priority order. Returns (spans, Counter).
    spans: list of (start, end, placeholder, source, label, score, trimmed), sorted by start.
    Within a tier a candidate is dropped if it overlaps a kept span of that tier (v1 rule). Across tiers a candidate
    overlapping a higher tier is cut back to the uncovered pieces (white space trimmed, at least one letter or digit)."""
    kept_prev, spans, st = [], [], Counter()
    for name, cands in tiers:
        taken = []
        for c in sorted(cands, key=tier_sort_key(name)):
            st[f"{c.source}:candidates"] += 1
            pieces = _subtract(c.s, c.e, kept_prev)
            if not pieces:
                st[f"{c.source}:dropped_covered_by_higher_tier"] += 1
                continue
            whole = pieces == [(c.s, c.e)]
            got = False
            for a, b in pieces:
                if not whole:
                    while a < b and text[a].isspace():
                        a += 1
                    while b > a and text[b - 1].isspace():
                        b -= 1
                    if not any(ch.isalnum() for ch in text[a:b]):
                        continue
                if any(a < e and b0 < b for b0, e in taken):
                    continue
                taken.append((a, b))
                spans.append((a, b, c.placeholder, c.source, c.label, c.score, 0 if whole else 1))
                st[f"{c.source}:kept" if whole else f"{c.source}:kept_trimmed_piece"] += 1
                got = True
            if not got:
                st[f"{c.source}:dropped_overlap" if whole else f"{c.source}:dropped_covered_by_higher_tier"] += 1
        kept_prev = _union(kept_prev + taken)
    spans.sort(key=lambda x: (x[0], x[1], x[3], x[4]))
    return spans, st


# ----------------------------------------------------------------------------- statistics (counts only)
def tier_of(source):
    return TIER_OF_SOURCE.get(source, "v1_rest")


def word_stats(text, spans):
    """Words are maximal runs of non-white-space on the original text. A word is removed if any span overlaps it.
    Returns Counter: words, removed, and only_<tier> (words touched by that tier and no other)."""
    ivs = {}
    for s, e, _p, src, *_ in spans:
        ivs.setdefault(tier_of(src), []).append((s, e))
    order = ["v1_row_name", "au_pattern", "v1_rest"]
    res = Counter()
    for m in WORD_RE.finditer(text):
        res["words"] += 1
        hit = [t for t in order if any(m.start() < e and s < m.end() for s, e in ivs.get(t, ()))]
        if hit:
            res["removed"] += 1
            if len(hit) == 1:
                res["only_" + hit[0]] += 1
    return res


def only_placeholders(out_text):
    """True if the text has placeholders but no letter or digit outside them."""
    rest = PLACEHOLDER_ANY.sub(" ", out_text)
    return bool(PLACEHOLDER_ANY.search(out_text)) and not any(ch.isalnum() for ch in rest)


def has_alnum(text):
    return any(ch.isalnum() for ch in text)
