"""The config lines `triage route --gateway-config` prints: valid TOML, safe file names."""

import tomllib
from pathlib import Path

import pytest

from triage.route.gateway import gateway_config

ROUTE = Path("out") / "route.json"


def test_config_is_toml_that_lists_the_route():
    text = gateway_config("ticket-routing", ROUTE)
    assert tomllib.loads(text) == {
        "tenants": {"CUSTOMER": {"routes": ["routes/ticket-routing.json"]}}
    }
    assert f"# Copy {ROUTE} to routes/ticket-routing.json" in text


@pytest.mark.parametrize(
    ("feature", "name"),
    [
        ("Invoice extraction", "Invoice-extraction"),
        ("billing/refunds", "billing-refunds"),
        ("../../etc", "etc"),
        ('a"b\\c\nd', "a-b-c-d"),
        ("résumé_v2.1", "résumé_v2.1"),
        ("???", "route"),
        (None, "route"),
    ],
)
def test_file_name_is_safe_for_any_feature(feature, name):
    config = tomllib.loads(gateway_config(feature, ROUTE))
    assert config["tenants"]["CUSTOMER"]["routes"] == [f"routes/{name}.json"]
