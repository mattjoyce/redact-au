"""Redactor: text in, redacted text and spans out (stage 1, local only).

    from redact_au import Redactor
    r = Redactor(clients=["Jane Citizen"], staff=["Alex Rowan"], corpus=texts)
    res = r.redact("Jane Citizen rang 0412 345 678", client="Jane Citizen", author="Alex Rowan")
    res.text        # "[CLIENT] rang [PHONE]"
    res.spans       # spans on the input text's offsets

Spans are tuples (start, end, placeholder, source, label, score, trimmed). Blank text (white space only) passes through unchanged.
Everything runs on this machine. Privacy: nothing here prints or stores text.
"""
from dataclasses import dataclass

from .recipe import canon_sha, load_recipe, sha256_text, stage1_params, verify_pins
from .initials import RowInitials
from .stage1 import V1, assemble_stage1, build_deidentifier, load_au_patterns, spacy_ents


@dataclass
class Result:
    text: str
    spans: list


class Redactor:
    """clients, staff: names known in advance (they form the name list; each text's own client/author get [CLIENT]/[STAFF]).
    corpus: texts used to tell names from ordinary words (a name token used 20+ times in lowercase there is not matched on
    its own). Use the whole collection being de-identified so that a text's result does not depend on which texts are in a batch.
    recipe: path or dict (default: the bundled recipes/default.json). nlp: a loaded spaCy pipeline (default: en_core_web_lg
    loaded as the recipe says)."""

    def __init__(self, clients=(), staff=(), corpus=(), recipe=None, nlp=None, check_pins=True):
        if isinstance(recipe, dict):
            self.recipe, self.recipe_sha = recipe, canon_sha(recipe)
        else:
            self.recipe, self.recipe_sha = load_recipe(recipe)
        if check_pins:
            verify_pins(self.recipe)
        self.clients, self.staff = sorted(set(clients)), sorted(set(staff))
        corpus = list(corpus)
        self.dei = build_deidentifier(self.clients, self.staff, corpus, nlp=nlp)
        self.v1 = V1(self.dei)
        self.au_patterns = load_au_patterns(self.recipe)
        self.initials = RowInitials(self.dei, self.recipe.get("row_initials"))
        self._names_info = {"clients": len(self.clients), "staff": len(self.staff), "clients_sha256": sha256_text("\n".join(self.clients)),
                            "staff_sha256": sha256_text("\n".join(self.staff)), "corpus_texts": len(corpus),
                            "unambiguous_name_tokens": len(self.dei.safe)}

    @property
    def nlp(self):
        return self.dei.nlp

    def fingerprint(self):
        """What decides stage 1 output: stage-1 recipe parts, spaCy versions, name list digests, corpus size. Same fingerprint and
        same input give the same stage1_text. Counts and digests only, no names."""
        meta = self.nlp.meta
        spacy_info = {"model": meta.get("name"), "model_version": meta.get("version"), "spacy_version": meta.get("spacy_version")}
        info = {"stage1": stage1_params(self.recipe), "names": self._names_info, "spacy": spacy_info}
        return {"stage1_sha256": canon_sha(info), "recipe_sha256": self.recipe_sha, **info}

    # ------------------------------------------------------------------ stage 1
    def ents(self, texts, n_process=1, batch_size=64):
        """spaCy entities (label, start, end) per text, for passing to stage1(..., ents=...) or caching."""
        return [spacy_ents(d) for d in self.nlp.pipe(texts, batch_size=batch_size, n_process=n_process)]

    def stage1(self, text, client="", author="", ents=None):
        """Returns (stage1_text, spans on `text` offsets)."""
        if text.strip() == "":
            return text, []
        if ents is None:
            ents = spacy_ents(self.nlp(text))
        out, final, _ = assemble_stage1(self.v1, text, client or "", author or "", ents, self.au_patterns, initials=self.initials)
        return out, final

    # ------------------------------------------------------------------ redact
    def redact(self, text, client="", author=""):
        return self.redact_many([text], [client], [author])[0]

    def redact_many(self, texts, clients=None, authors=None, n_process=1):
        """One Result per text. spaCy runs once over all non-blank texts (n_process workers)."""
        texts = list(texts)
        clients = list(clients) if clients is not None else [""] * len(texts)
        authors = list(authors) if authors is not None else [""] * len(texts)
        live = [i for i, t in enumerate(texts) if t.strip()]
        ents = dict(zip(live, self.ents([texts[i] for i in live], n_process=n_process)))
        return [Result(*self.stage1(t, c, a, ents.get(i, []))) for i, (t, c, a) in enumerate(zip(texts, clients, authors))]
