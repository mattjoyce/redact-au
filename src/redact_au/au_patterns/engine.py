"""Shared pattern engine: load au_id_patterns.json, compile, find matches.

Privacy: functions return counts or (start, end) spans only; nothing here
prints or stores matched text.
"""
import json
import os
import re

try:
    from . import validators as _v
except ImportError:  # run as a script from this folder
    import validators as _v

HERE = os.path.dirname(os.path.abspath(__file__))
PATTERNS_PATH = os.path.join(HERE, "au_id_patterns.json")
PLACEHOLDER_RE = re.compile(r"\[[A-Z][A-Z0-9_ /-]*\]")
_CTX_TAIL = r"[\s:#=\-.()]*(?:(?:is|was|of)[\s:#=\-.()]+)?$"


class Pattern:
    def __init__(self, d):
        self.d = d
        self.id = d["id"]
        self.tier = d["tier"]
        fl = 0
        for f in d["flags"]:
            fl |= getattr(re, f)
        self.rx = re.compile(d["regex"], fl)
        self.validator = _v.VALIDATORS[d["validator"]] if d["validator"] else None
        self.window = d.get("context_window_chars") or 0
        self.ctx = (re.compile(d["context_regex"] + _CTX_TAIL, re.I) if d["requires_context"] else None)

    def scan(self, text):
        """Return (regex_hits, pre_validation, post_validation) for one text.
        regex_hits = raw regex matches; pre = those that also satisfy context;
        post = those that also pass the validator (validator-less: post == pre)."""
        hits = pre = post = 0
        for m in self.rx.finditer(text):
            hits += 1
            if self.ctx is not None:
                before = text[max(0, m.start() - self.window):m.start()]
                if not self.ctx.search(before):
                    continue
            pre += 1
            if self.validator is not None and not self.validator(m.group(0)):
                continue
            post += 1
        return hits, pre, post

    def spans(self, text):
        """Post-validation (start, end) spans."""
        out = []
        for m in self.rx.finditer(text):
            if self.ctx is not None:
                before = text[max(0, m.start() - self.window):m.start()]
                if not self.ctx.search(before):
                    continue
            if self.validator is not None and not self.validator(m.group(0)):
                continue
            out.append((m.start(), m.end()))
        return out


def load_patterns(path=PATTERNS_PATH):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    return doc, [Pattern(p) for p in doc["patterns"]]


def mask_placeholders(text):
    """Blank out v1 placeholders (e.g. [CLIENT], [PHONE]) so they cannot be matched.
    Replaced by NUL characters of equal length (not whitespace, not a word char)."""
    return PLACEHOLDER_RE.sub(lambda m: "\x00" * len(m.group(0)), text)
