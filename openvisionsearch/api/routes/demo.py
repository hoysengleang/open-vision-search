"""A drop-an-image demo page for trying the /v1 API in a browser."""

from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

DEMO_PAGE = Path(__file__).resolve().parent.parent.parent / "static" / "demo.html"


@lru_cache
def _demo_page() -> str:
    return DEMO_PAGE.read_text(encoding="utf-8")


@router.get("/demo", include_in_schema=False)
def demo_page() -> HTMLResponse:
    # The page talks to /v1 with the key the visitor types in. It holds no
    # credentials itself, so serving it needs none.
    return HTMLResponse(
        _demo_page(),
        headers={
            "Content-Security-Policy": (
                "default-src 'self'; img-src 'self' blob: data: https: http:; "
                "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                "connect-src 'self'; frame-ancestors 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )
