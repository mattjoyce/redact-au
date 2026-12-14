"""redact_au: local de-identification of free text.

Stage 1, local: rules, name list, spaCy entities and Australian identifier patterns. Nothing leaves this machine.
See README.md and recipes/default.json.
"""
from .pipeline import Redactor, Result
from .recipe import canon_sha, load_recipe, sha256_text, stage1_params

__all__ = ["Redactor", "Result", "load_recipe", "canon_sha", "sha256_text", "stage1_params"]
__version__ = "0.3.0"
