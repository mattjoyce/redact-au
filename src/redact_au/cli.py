"""Command line. Everything runs on this machine. Commands print counts only, never text.

  redact-au redact   notes.jsonl --out redacted.jsonl [--record run.json]
  redact-au tokenise notes.jsonl --body body.jsonl --sidecar KEYS/sidecar.jsonl --retain-days N [--record run.json]
  redact-au restore  processed.jsonl --sidecar KEYS/sidecar.jsonl --out restored.jsonl [--strict] [--record run.json]
  redact-au evaluate gold.jsonl --report report.json [--record run.json]
  redact-au purge-sidecars KEYS/*.jsonl [--dry-run]

Common options for redact, tokenise and evaluate: --clients FILE, --staff FILE (name lists, one per line; each note's own
client/author are always added), --n-process N. The corpus that tells names from ordinary words is the input texts.

notes.jsonl:     {"id", "text", "client": optional, "author": optional} per line.
redacted.jsonl:  {"id", "text"} with placeholders such as [CLIENT].
body.jsonl:      {"id", "text"} with tokens such as [CLIENT_1].
sidecar.jsonl:   the values behind the tokens: the re-identification key. It must be in a different folder from the body,
                 is written with permissions 600, and carries a retention date; restore refuses expired rows.
gold.jsonl:      hand-annotated notes, see redact_au.evaluate.
--record:        a counts-only run record (redact_au.records), written once with permissions 600 (an audit trail).
"""
import argparse
import json
import os
import sys
from collections import Counter


def _read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def _write_jsonl(path, rows, private=False):
    if private:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        f = os.fdopen(fd, "w", encoding="utf-8")
    else:
        f = open(path, "w", encoding="utf-8")
    with f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _lines(path):
    return [l.strip() for l in open(path, encoding="utf-8") if l.strip()] if path else []


def _redactor(a, notes):
    from .pipeline import Redactor
    clients = set(_lines(a.clients)) | {n["client"] for n in notes if n.get("client")}
    staff = set(_lines(a.staff)) | {n["author"] for n in notes if n.get("author")}
    return Redactor(clients=clients, staff=staff, corpus=[n.get("text") or "" for n in notes])


def _name_inputs(a):
    return {k: p for k, p in (("clients", a.clients), ("staff", a.staff)) if p}


def _finish(a, command, started, counts, redactor=None, inputs=None, outputs=None, settings=None):
    if getattr(a, "record", None):
        from .records import run_record, write_record
        write_record(a.record, run_record(command, started, redactor, inputs, outputs, dict(counts), settings))
    print(json.dumps(dict(counts)))


def _check_record_path(a):
    if getattr(a, "record", None) and os.path.exists(a.record):
        sys.exit("run record already exists; records are never overwritten")


def cmd_redact(a):
    from .records import utc_now
    started = utc_now()
    notes = _read_jsonl(a.notes)
    r = _redactor(a, notes)
    res = r.redact_many([n.get("text") or "" for n in notes], [n.get("client") or "" for n in notes],
                        [n.get("author") or "" for n in notes], n_process=a.n_process)
    st = Counter(notes=len(notes))
    for x in res:
        st["notes_with_redactions"] += bool(x.spans)
        st["redactions"] += len(x.spans)
        for sp in x.spans:
            st["placeholder:" + sp[2]] += 1
    _write_jsonl(a.out, [{"id": n.get("id", i), "text": x.text} for i, (n, x) in enumerate(zip(notes, res))])
    _finish(a, "redact", started, st, r, {"notes": a.notes, **_name_inputs(a)}, {"redacted": a.out})


def cmd_tokenise(a):
    from .records import check_separate, retention_fields, utc_now
    from .reversible import tokenise
    started = utc_now()
    check_separate(a.body, a.sidecar)
    if a.retain_days <= 0:
        sys.exit("--retain-days must be at least 1")
    notes = _read_jsonl(a.notes)
    r = _redactor(a, notes)
    texts = [n.get("text") or "" for n in notes]
    live = [i for i, t in enumerate(texts) if t.strip()]
    ents = dict(zip(live, r.ents([texts[i] for i in live], n_process=a.n_process)))
    ret = retention_fields(a.retain_days, started)
    bodies, sides, st = [], [], Counter()
    for i, n in enumerate(notes):
        body, sc = tokenise(r, texts[i], n.get("client") or "", n.get("author") or "", ents=ents.get(i, []))
        bodies.append({"id": n.get("id", i), "text": body})
        sides.append({"id": n.get("id", i), **ret, **sc})
        st["notes"] += 1
        st["tokens"] += len(sc["values"])
        st["occurrences"] += len(sc["occurrences"])
    _write_jsonl(a.body, bodies)
    _write_jsonl(a.sidecar, sides, private=True)
    _finish(a, "tokenise", started, st, r, {"notes": a.notes, **_name_inputs(a)}, {"body": a.body, "sidecar": a.sidecar},
            {"retain_days": a.retain_days, "retain_until": ret["retain_until"]})


def cmd_restore(a):
    from .records import expired, utc_now
    from .reversible import restore
    started = utc_now()
    side = {s["id"]: s for s in _read_jsonl(a.sidecar)}
    out, st = [], Counter()
    for row in _read_jsonl(a.processed):
        sc = side.get(row["id"])
        if sc is None:
            st["notes_without_sidecar_row"] += 1
            if a.strict:
                sys.exit("a note has no sidecar row")
            continue
        if expired(sc, started):
            sys.exit("sidecar is past its retention date: it must be purged, not used")
        text, rep = restore(row["text"], sc, strict=a.strict)
        out.append({"id": row["id"], "text": text, "report": rep})
        st["notes"] += 1
        st["notes_with_missing_tokens"] += bool(rep["missing"])
        st["notes_with_unknown_tokens"] += bool(rep["unknown"])
        st["exact_roundtrip"] += rep["exact_roundtrip"]
    _write_jsonl(a.out, out, private=True)
    _finish(a, "restore", started, st, None, {"processed": a.processed, "sidecar": a.sidecar}, {"restored": a.out},
            {"strict": a.strict})


def cmd_evaluate(a):
    from .evaluate import evaluate
    from .records import utc_now
    started = utc_now()
    if os.path.exists(a.report):
        sys.exit("report already exists")
    rows = _read_jsonl(a.gold)
    r = _redactor(a, rows)
    rep = evaluate(r, rows, n_process=a.n_process)
    fd = os.open(a.report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1)
        f.write("\n")
    o = rep["overall"]
    _finish(a, "evaluate", started, {"notes": rep["notes"], "identifiers": o["total"], "caught": o["caught"],
                                     "partial": o["partial"], "missed": o["missed"]},
            r, {"gold": a.gold, **_name_inputs(a)}, {"report": a.report})


def cmd_purge(a):
    from .records import expired, utc_now
    now, st = utc_now(), Counter()
    for p in a.sidecars:
        rows = _read_jsonl(p)
        if rows and all("retain_until" in r for r in rows) and all(expired(r, now) for r in rows):
            st["expired_files"] += 1
            if not a.dry_run:
                os.remove(p)
                st["deleted_files"] += 1
        else:
            st["kept_files"] += 1
    print(json.dumps(dict(st)))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="redact-au", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def names(p):
        p.add_argument("--clients"); p.add_argument("--staff"); p.add_argument("--n-process", type=int, default=1)
        p.add_argument("--record")

    d = sub.add_parser("redact")
    d.add_argument("notes"); d.add_argument("--out", required=True); names(d)
    t = sub.add_parser("tokenise")
    t.add_argument("notes"); t.add_argument("--body", required=True); t.add_argument("--sidecar", required=True)
    t.add_argument("--retain-days", type=int, required=True); names(t)
    r = sub.add_parser("restore")
    r.add_argument("processed"); r.add_argument("--sidecar", required=True); r.add_argument("--out", required=True)
    r.add_argument("--strict", action="store_true"); r.add_argument("--record")
    e = sub.add_parser("evaluate")
    e.add_argument("gold"); e.add_argument("--report", required=True); names(e)
    g = sub.add_parser("purge-sidecars")
    g.add_argument("sidecars", nargs="+"); g.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    _check_record_path(a)
    {"redact": cmd_redact, "tokenise": cmd_tokenise, "restore": cmd_restore, "evaluate": cmd_evaluate,
     "purge-sidecars": cmd_purge}[a.cmd](a)


if __name__ == "__main__":
    main()
