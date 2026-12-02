from __future__ import annotations

import re
from pathlib import Path

TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates"

XML_DECL = '<?xml version="1.0" encoding="utf-8"?>'


def esc(value) -> str:
    """Escape text for an XML attribute or element (double-quoted attributes)."""
    s = "" if value is None else str(value)
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def load_template(name: str) -> str:
    return (TEMPLATE_DIR / name).read_text(encoding="utf-8")


def safe_name(s: str) -> str:
    """Object names (cube views, components): letters, digits and underscores only."""
    return re.sub(r"[^A-Za-z0-9_]+", "_", str(s)).strip("_") or "Unnamed"


def fmt_number(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else repr(float(x))
