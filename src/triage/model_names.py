"""Readable Claude model names: 'claude-haiku-5-5' -> 'Haiku 5.5'."""

from __future__ import annotations


def display_name(model: str) -> str:
    """'claude-haiku-5-5' -> 'Haiku 5.5', 'claude-3-7-sonnet-20250219' -> 'Sonnet 3.7'.

    Anything that isn't a Claude model id comes back unchanged.
    """
    parts = model.split("-")
    if parts[0] != "claude" or len(parts) < 2:
        return model
    if len(parts[-1]) == 8 and parts[-1].isdigit():  # a snapshot date
        parts = parts[:-1]
    words = [p for p in parts[1:] if p.isalpha()]
    numbers = [p for p in parts[1:] if p.isdigit()]
    if len(words) != 1 or len(words) + len(numbers) != len(parts) - 1:
        return model
    return f"{words[0].title()} {'.'.join(numbers)}".strip()
