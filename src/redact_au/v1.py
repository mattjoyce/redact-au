"""v1 rule engine: regexes, name list and spaCy entities with role placeholders.

The caller supplies texts, client names, staff names and the lowercase-frequency corpus. Deidentifier takes an optional
ready-made spaCy `nlp`, and run() takes `n_process`. tests/test_au_patterns.py holds a fixed copy of REGEXES and fails if
they change.

Privacy: nothing here prints or stores text.
"""
import re
import sys
from collections import Counter

# Words before a name that tell us the person's role.
ROLE_WORDS = {
    "daughter": "DAUGHTER", "son": "SON", "wife": "SPOUSE", "husband": "SPOUSE",
    "partner": "SPOUSE", "spouse": "SPOUSE", "sister": "FAMILY_MEMBER",
    "brother": "FAMILY_MEMBER", "mother": "FAMILY_MEMBER", "father": "FAMILY_MEMBER",
    "mum": "FAMILY_MEMBER", "dad": "FAMILY_MEMBER", "niece": "FAMILY_MEMBER",
    "nephew": "FAMILY_MEMBER", "grandson": "FAMILY_MEMBER",
    "granddaughter": "FAMILY_MEMBER", "grandchild": "FAMILY_MEMBER",
    "aunt": "FAMILY_MEMBER", "uncle": "FAMILY_MEMBER", "cousin": "FAMILY_MEMBER",
    "friend": "FRIEND", "neighbour": "NEIGHBOUR", "neighbor": "NEIGHBOUR",
    "dr": "DOCTOR", "doctor": "DOCTOR", "gp": "DOCTOR", "nurse": "NURSE",
    "rn": "NURSE", "en": "NURSE", "carer": "STAFF", "cw": "STAFF", "sw": "STAFF",
    "coordinator": "STAFF", "manager": "STAFF", "physio": "CLINICIAN",
    "ot": "CLINICIAN", "podiatrist": "CLINICIAN", "pharmacist": "CLINICIAN",
}
HONORIFICS = {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "sr", "jr"}

STREET_TYPES = (r"Street|St|Road|Rd|Avenue|Ave|Drive|Dr|Court|Ct|Place|Pl|Crescent|Cres|"
                r"Lane|Ln|Parade|Pde|Way|Close|Cl|Terrace|Tce|Highway|Hwy|Boulevard|Blvd|"
                r"Circuit|Cct|Grove|Gr|Square|Sq|Esplanade|Esp|Rise|View|Walk|Track")
STATES = r"NSW|VIC|QLD|ACT|SA|WA|TAS|NT"

# (regex, placeholder) in priority order.
REGEXES = [
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), "[EMAIL]"),
    (re.compile(r"\b(?:https?://|www\.)\S+", re.I), "[URL]"),
    (re.compile(r"\b(?:D\.?O\.?B\.?|date of birth|born(?: on)?)\s*[:\-]?\s*"
                r"\d{1,2}[/.\- ](?:\d{1,2}|[A-Za-z]{3,9})[/.\- ]\d{2,4}", re.I), "[DATE_OF_BIRTH]"),
    (re.compile(r"(?<!\w)(?:\+?61[ -]?|0)[2-478](?:[ -]?\d){8}(?!\d)"), "[PHONE]"),
    (re.compile(r"(?<!\w)(?:1300|1800)(?:[ -]?\d){6}(?!\d)|(?<!\w)13(?:[ -]?\d){4}(?!\d)"), "[PHONE]"),
    (re.compile(r"(?<![\d/.])\d{4}[ -]\d{4}(?![\d/.])"), "[PHONE]"),
    (re.compile(r"\b(?:(?:Unit|Apt|Apartment|Flat|Lot)\s*\d+[A-Za-z]?,?\s*)?\d+[A-Za-z]?(?:\s*/\s*\d+[A-Za-z]?)?"
                r"(?:-\d+)?\s+(?:[A-Z][a-zA-Z'-]+\s+){1,3}(?:" + STREET_TYPES + r")\b\.?"), "[ADDRESS]"),
    (re.compile(r"\b(?:[A-Z][a-zA-Z'-]+\s+){1,3}(?:" + STATES + r")\s*\d{4}\b"), "[LOCATION]"),
    (re.compile(r"(?<![\w.])\d{6,}(?![\w.])"), "[IDENTIFIER]"),
    (re.compile(r"\b[A-Z]{1,4}-?\d{5,}\b"), "[IDENTIFIER]"),
]


def name_tokens(full):
    return [t for t in re.findall(r"[A-Za-z][A-Za-z'\-]*", str(full))
            if t.lower() not in HONORIFICS]


def lowercase_freq(texts, tokens):
    """How often each name token appears in all-lowercase in the corpus.
    Frequent lowercase use => it's an ordinary word (will, may, rose, hill...)."""
    want = {t.lower() for t in tokens}
    c = Counter()
    for txt in texts:
        for w in re.findall(r"\b[a-z][a-z'\-]*\b", txt):
            if w in want:
                c[w] += 1
    return c


class Deidentifier:
    def __init__(self, clients, staff, corpus, nlp=None):
        if nlp is None:
            import spacy
            nlp = spacy.load("en_core_web_lg", disable=["parser", "lemmatizer", "tagger",
                                                        "attribute_ruler", "senter"])
            nlp.max_length = 100_000
        self.nlp = nlp
        all_tokens = {t for n in clients | staff for t in name_tokens(n)}
        lf = lowercase_freq(corpus, all_tokens)
        stop = self.nlp.Defaults.stop_words
        # Single tokens safe to replace anywhere they appear capitalised.
        self.safe = {t for t in all_tokens
                     if len(t) >= 3 and lf[t.lower()] < 20 and t.lower() not in stop
                     and t.lower() not in ROLE_WORDS}
        self.staff_tokens = {t for n in staff for t in name_tokens(n)} & self.safe
        self.client_tokens = {t for n in clients for t in name_tokens(n)} & self.safe
        self.staff_full = {" ".join(name_tokens(n)) for n in staff if len(name_tokens(n)) >= 2}
        self.client_full = {" ".join(name_tokens(n)) for n in clients if len(name_tokens(n)) >= 2}
        # Case-insensitive, but matches must start with a capital (filtered in spans()).
        self.staff_re = self._alt_re(self.staff_full | self.staff_tokens, re.I)
        self.other_re = self._alt_re((self.client_full | self.client_tokens)
                                     - self.staff_full - self.staff_tokens, re.I)

    @staticmethod
    def _alt_re(words, flags=0):
        if not words:
            return None
        alts = sorted(words, key=len, reverse=True)
        pat = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in alts)
        return re.compile(r"(?<![\w])(?:" + pat + r")(?![\w])", flags)

    @staticmethod
    def _case_variants(words):
        out = set()
        for w in words:
            out.update({w, w.upper(), w.title()})
        return out

    def _row_res(self, name, min_len):
        """Row's own client/author: unambiguous parts match in any case;
        ambiguous parts (ordinary words) only in Title/UPPER case."""
        toks = name_tokens(name)
        anycase = {t for t in toks if t in self.safe}
        if len(toks) >= 2:
            anycase.add(" ".join(toks))
            anycase.add(f"{toks[0]} {toks[-1]}")
        cased = self._case_variants(t for t in toks if len(t) >= min_len and t not in self.safe)
        return self._alt_re(anycase, re.I), self._alt_re(cased)

    @staticmethod
    def _role_before(text, start):
        prev = re.findall(r"[A-Za-z]+", text[max(0, start - 40):start])
        for w in reversed(prev[-3:]):
            r = ROLE_WORDS.get(w.lower())
            if r:
                return r
        return None

    def spans(self, text, client, author, doc):
        found = []  # (start, end, label, priority)
        for rx, lab in REGEXES:
            for m in rx.finditer(text):
                found.append((m.start(), m.end(), lab, 0))
        ci, cc = self._row_res(client, 2)
        ai, ac = self._row_res(author, 3)
        for rx, lab, pri, need_cap in [(ci, "[CLIENT]", 1, False), (cc, "[CLIENT]", 1, False),
                                       (ai, "[STAFF]", 1, False), (ac, "[STAFF]", 1, False),
                                       (self.staff_re, "[STAFF]", 2, True),
                                       (self.other_re, None, 2, True)]:
            if rx is None:
                continue
            for m in rx.finditer(text):
                if need_cap and not m.group(0)[0].isupper():
                    continue
                l = lab or f"[{self._role_before(text, m.start()) or 'PERSON'}]"
                found.append((m.start(), m.end(), l, pri))
        for ent in doc.ents:
            if ent.label_ == "PERSON" and ent.text[:1].isupper():
                role = self._role_before(text, ent.start_char)
                found.append((ent.start_char, ent.end_char, f"[{role or 'PERSON'}]", 3))
            elif ent.label_ in ("GPE", "LOC", "FAC") and ent.text[:1].isupper():
                found.append((ent.start_char, ent.end_char, "[LOCATION]", 4))
        # Resolve overlaps: keep higher priority (lower number), then longer span.
        found.sort(key=lambda s: (s[3], -(s[1] - s[0])))
        taken, keep = [], []
        for s in found:
            if any(s[0] < e and b < s[1] for b, e in taken):
                continue
            taken.append((s[0], s[1]))
            keep.append(s)
        return sorted(keep)

    def apply(self, text, spans):
        out, pos = [], 0
        for b, e, lab, _ in spans:
            out.append(text[pos:b])
            out.append(lab)
            pos = e
        out.append(text[pos:])
        res = "".join(out)
        # Collapse "Mr [CLIENT]" -> "[CLIENT]", and repeated placeholders.
        res = re.sub(r"\b(?:Mr|Mrs|Ms|Miss|Mx)\.?\s+(\[[A-Z_]+\])", r"\1", res)
        res = re.sub(r"(\[[A-Z_]+\])(?:\s+\1)+", r"\1", res)
        return res

    def run(self, texts, clients, authors, n_process=4):
        docs = self.nlp.pipe(texts, batch_size=64, n_process=n_process)
        out = []
        for i, (t, c, a, d) in enumerate(zip(texts, clients, authors, docs)):
            out.append(self.apply(t, self.spans(t, c, a, d)) if t else t)
            if i and i % 5000 == 0:
                print(f"  {i}/{len(texts)}", file=sys.stderr)
        return out


def leak_check(clients, authors, outputs, safe):
    """Count texts where the row's own client/author name token (one of the unambiguous `safe` tokens) survives, case-insensitive."""
    leaks = 0
    for c, a, n in zip(clients, authors, outputs):
        toks = [t for t in name_tokens(c) + name_tokens(a) if t in safe]
        low = str(n).lower()
        if any(re.search(r"\b" + re.escape(t.lower()) + r"\b", low) for t in toks):
            leaks += 1
    return leaks
