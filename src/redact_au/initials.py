"""Initials of the note's own client and author (recipe "row_initials").

For a name with 2 or more parts, e.g. "Kim Doe" (or "Mary Anne Kemp"):
  block       KD, K.D., K. D., K.D  (and MAK / MK for three parts). Upper case only. Skipped if the block is in the
              recipe's `exclude` list (clinical and common abbreviations such as RN, OT, BP, states such as WA).
  with surname  K Doe, K. Doe, Doe K, Doe, K.  The surname is matched the way v1 matches the note's own names:
              any case if it is an unambiguous name part, else Title or UPPER case only. The trailing form is skipped when
              the initial is "I" ("told Doe I would ...").
Only the note's own client and author are used: initials of every listed name would cover almost every pair of capitals.
Candidates go in the v1_row_name tier with priority 1 and the same placeholders ([CLIENT], [STAFF]), so the longer
"K Doe" wins over "Doe" and no stray letter is left.

Privacy: no text is printed or stored here.
"""
import re

from . import v1 as D
from .spans import Cand


def _surname_re(dei, surname):
    if surname in dei.safe:
        return f"(?i:{re.escape(surname)})"
    return "(?:" + "|".join(re.escape(v) for v in sorted(dei._case_variants([surname]), key=len, reverse=True)) + ")"


def build_patterns(dei, name, exclude):
    """[(compiled regex, sub-label)] for one name. Empty for names with fewer than 2 parts."""
    toks = D.name_tokens(name)
    if len(toks) < 2:
        return []
    ex = {e.upper() for e in exclude}
    blocks = []
    for parts in ([toks[0], toks[-1]], toks) if len(toks) > 2 else ([toks[0], toks[-1]],):
        letters = [t[0].upper() for t in parts]
        if "".join(letters) in ex:
            continue
        plain = "".join(letters)
        dotted = r"\.\s?".join(letters) + r"\.?"
        blocks.append(f"(?:{re.escape(plain)}|{dotted})")
    out = []
    if blocks:
        out.append((re.compile(r"(?<![\w.])(?:" + "|".join(sorted(set(blocks), key=len, reverse=True)) + r")(?![\w]|\.\w)"), "initials"))
    f, sur = toks[0][0].upper(), _surname_re(dei, toks[-1])
    out.append((re.compile(rf"(?<![\w.]){f}\.?\s+{sur}(?![\w])"), "initial_surname"))
    if f != "I":
        out.append((re.compile(rf"(?<![\w.]){sur},?\s+{f}\b\.?(?![\w])"), "surname_initial"))
    return out


class RowInitials:
    def __init__(self, dei, cfg):
        self.dei, self.cfg = dei, cfg or {}
        self.enabled = bool(self.cfg.get("enabled"))
        self.exclude = self.cfg.get("exclude", [])
        self._cache = {}

    def _patterns(self, name):
        if name not in self._cache:
            self._cache[name] = build_patterns(self.dei, name, self.exclude)
        return self._cache[name]

    def candidates(self, text, client, author):
        if not self.enabled:
            return []
        out = []
        for name, ph, who in ((client, "[CLIENT]", "client"), (author, "[STAFF]", "author")):
            if not name:
                continue
            for rx, sub in self._patterns(name):
                for m in rx.finditer(text):
                    out.append(Cand(m.start(), m.end(), ph, "row_initials", f"{who}_{sub}", None, 1))
        return out
