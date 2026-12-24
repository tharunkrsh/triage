"""The config lines that list a route in an LLM gateway, for `triage route --gateway-config`.

triage never runs or talks to a gateway: this only prints text for its operator to paste.
"""

from __future__ import annotations

import re
from pathlib import PurePath


def _file_stem(feature: str | None) -> str:
    """The feature as a file name that also needs no escaping inside a TOML string."""
    return re.sub(r"[^\w.-]+", "-", feature or "").strip("-.") or "route"


def gateway_config(feature: str | None, route_json: PurePath) -> str:
    """TOML, comments included, listing the route file under one customer's table."""
    name = f"routes/{_file_stem(feature)}.json"
    return (
        f"# Copy {route_json} to {name}, next to the gateway's config file.\n"
        "# CUSTOMER is the customer whose logs this route learned from. If its table is already\n"
        "# there, add only the routes line; if it already has one, add this file to the list.\n"
        "[tenants.CUSTOMER]\n"
        f'routes = ["{name}"]'
    )
