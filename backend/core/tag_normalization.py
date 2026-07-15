from __future__ import annotations

import re


_SPACE_RE = re.compile(r"\s+")


def normalize_tag_name(name: str) -> str:
    collapsed = _SPACE_RE.sub(" ", (name or "").strip())
    return collapsed.lower()
