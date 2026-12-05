"""Sanitization helpers for rendering remote-sourced strings in the terminal."""

import re

from rich.markup import escape

# CSI sequences (colors, cursor moves) and OSC sequences (hyperlinks) that a
# terminal would interpret; rich passes these through to the output unchanged.
_ANSI_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
)


def strip_ansi(text: str) -> str:
    """Remove terminal escape sequences from text."""
    return _ANSI_RE.sub("", text)


def safe_text(text: str) -> str:
    """Neutralize a remote string for rich markup rendering.

    Strips ANSI escapes (which rich passes through to the terminal) and
    escapes rich markup, so bracketed content renders literally instead of
    being interpreted as style tags.
    """
    return escape(strip_ansi(text))
