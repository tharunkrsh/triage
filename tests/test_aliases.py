"""Readable names for API keys, workspaces and system prompts (`triage.aliases`)."""

import pytest

from triage.aliases import load_aliases, parse_alias_flags, read_alias_file, short_id


def write(tmp_path, text: str):
    p = tmp_path / "names.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_file_sections_merge_into_one_mapping(tmp_path):
    p = write(
        tmp_path,
        "api_keys:\n  key_a: Prod\nworkspaces:\n  ws_1: Legal\n"
        "system_prompts:\n  'sha256:abc': review prompt\n",
    )
    assert read_alias_file(p) == {"key_a": "Prod", "ws_1": "Legal", "sha256:abc": "review prompt"}


def test_empty_file_means_no_aliases(tmp_path):
    assert read_alias_file(write(tmp_path, "")) == {}


def test_flags_override_file(tmp_path):
    p = write(tmp_path, "api_keys:\n  key_a: Prod\n  key_b: Staging\n")
    names = load_aliases(p, ["key_a=Production", "ws_9=Ops"])
    assert names == {"key_a": "Production", "key_b": "Staging", "ws_9": "Ops"}


def test_flag_name_may_contain_equals_and_is_trimmed():
    assert parse_alias_flags([" key_a = a=b "]) == {"key_a": "a=b"}


@pytest.mark.parametrize("flag", ["key_a", "=Prod", "key_a=", "key_a=  "])
def test_bad_flags_rejected(flag):
    with pytest.raises(ValueError, match="--alias"):
        parse_alias_flags([flag])


def test_unknown_section_rejected(tmp_path):
    with pytest.raises(ValueError, match="keys"):
        read_alias_file(write(tmp_path, "keys:\n  key_a: Prod\n"))


def test_invalid_yaml_rejected(tmp_path):
    with pytest.raises(ValueError, match="not valid YAML"):
        read_alias_file(write(tmp_path, "api_keys: [unclosed\n"))


def test_missing_file_rejected(tmp_path):
    with pytest.raises(ValueError, match="cannot read"):
        read_alias_file(tmp_path / "missing.yaml")


def test_no_inputs_means_no_aliases():
    assert load_aliases() == {}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            "sha256:cf1c8807198c7d0945fce87f9d170efcaa245d0716aded744085ac7f88a5f43b",
            "prompt cf1c8807",
        ),
        ("apikey_01sKmKEzqRafckBT8bFiN9DY", "apikey_…N9DY"),
        ("wrkspc_01c6rsgA7KZm69wLcTSzrNa4", "wrkspc_…rNa4"),
        ("Prod backend", "Prod backend"),
        ("key_a", "key_a"),
        ("sha256:repeat-a", "sha256:repeat-a"),
        (None, ""),
    ],
)
def test_short_id(value, expected):
    assert short_id(value) == expected
