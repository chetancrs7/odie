"""Prompt templates, one text file per LLM node."""

from pathlib import Path

PROMPTS_DIR = Path(__file__).parent


def load_prompt(name: str) -> str:
    """Return a template without its comment lines, which start with a single `#` and a space."""
    lines = (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.startswith("# ")).strip()


def render_prompt(name: str, context: str) -> str:
    """Return the template with `{context}` filled in."""
    # Not str.format: the templates and the context may contain other braces.
    return load_prompt(name).replace("{context}", context)
