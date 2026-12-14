"""Recipe loading and the hashing rules used to fingerprint a run.

canon_sha(obj): SHA-256 of json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False) as UTF-8.
"""
import hashlib
import json
from pathlib import Path

DEFAULT_RECIPE = Path(__file__).resolve().parent / "recipes" / "default.json"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sha256_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def canon_sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def load_recipe(path=None):
    """Returns (recipe dict, canon_sha of it). path None: the bundled recipes/default.json."""
    with open(path or DEFAULT_RECIPE, encoding="utf-8") as f:
        r = json.load(f)
    return r, canon_sha(r)


def verify_pins(recipe, root=None):
    """Raise if a pinned file differs from the recipe. Paths in recipe pins.files are relative to `root` (default: this package).
    Returns {path: sha256}."""
    root = Path(root) if root else Path(__file__).resolve().parent
    out = {}
    for rel, want in recipe.get("pins", {}).get("files", {}).items():
        got = sha256_file(root / rel)
        if got != want:
            raise RuntimeError(f"pinned file changed: {rel} (expected {want[:12]}, found {got[:12]})")
        out[rel] = got
    return out


def stage1_params(recipe):
    """Recipe parts that decide stage 1 text. A change here needs a new stage 1 run. The name list and corpus are not in the
    recipe: fingerprint them separately (see Redactor.fingerprint)."""
    return {"v1": recipe["v1"], "au_patterns": recipe["au_patterns"], "merge_stage1": recipe["merge"]["stage1"],
            "row_initials": recipe.get("row_initials"), "pins": recipe.get("pins", {})}
