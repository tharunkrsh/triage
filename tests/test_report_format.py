"""Readable model names for the reports (`report/format.model_name`)."""

import pytest

from triage.report.format import model_name


@pytest.mark.parametrize(
    ("model", "name"),
    [
        ("claude-haiku-5-5", "Haiku 5.5"),
        ("claude-opus-5", "Opus 5"),
        ("claude-sonnet-4-6", "Sonnet 4.6"),
        ("claude-opus-4-1-20250805", "Opus 4.1"),
        ("claude-3-7-sonnet-20250219", "Sonnet 3.7"),
        ("claude-3-haiku-20240307", "Haiku 3"),
        ("mixed", "Mixed models"),
        (None, "Unknown"),
        ("gpt-4o", "gpt-4o"),  # not a Claude id: unchanged
        ("claude-sonnet-4-5-thinking", "claude-sonnet-4-5-thinking"),  # unexpected shape
    ],
)
def test_model_name(model, name):
    assert model_name(model) == name
