"""The title-match bonus: how well a photo matches "a photo of <title>".

CLIP embeds images and text in one space, so the same model that compares two
photos can also say whether a photo looks like what a product is called. The
bonus only reorders the visual shortlist; it never brings in a product the
photo does not already resemble.
"""

from __future__ import annotations

import hashlib
from typing import Optional

#: The exact prompt the weights were measured with. Changing it is a ranking
#: change: re-run benchmarks/product_relevance.py.
PROMPT = "a photo of {title}"


def title_prompt(title: Optional[str]) -> Optional[str]:
    if title is None or not title.strip():
        return None
    return PROMPT.format(title=title.strip())


def prompt_hash(prompt: str) -> str:
    return "sha256:" + hashlib.sha256(prompt.encode("utf-8")).hexdigest()
