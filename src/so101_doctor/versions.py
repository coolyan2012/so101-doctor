# Copyright 2026 Yan Xia
# SPDX-License-Identifier: Apache-2.0
"""Small version parsing helpers with no dependency on packaging."""

from __future__ import annotations


def parse_version(text: str | None) -> tuple[int, ...] | None:
    """Parse a dotted version, ignoring a local label such as ``+cu128``."""
    if not text:
        return None
    core = text.strip().split("+", 1)[0]
    if core.endswith(".dev0") or ".dev" in core:
        core = core.split(".dev", 1)[0]
    parts: list[int] = []
    for piece in core.split("."):
        digits = ""
        for char in piece:
            if char.isdigit():
                digits += char
            else:
                break
        if digits == "":
            break
        parts.append(int(digits))
    return tuple(parts) if parts else None


def version_at_least(text: str | None, minimum: tuple[int, ...]) -> bool:
    parsed = parse_version(text)
    if parsed is None:
        return False
    width = max(len(parsed), len(minimum))
    left = parsed + (0,) * (width - len(parsed))
    right = minimum + (0,) * (width - len(minimum))
    return left >= right
