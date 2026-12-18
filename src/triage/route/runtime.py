"""Use a `route.json` at request time: pick the model for one request, in plain Python.

This file needs only the Python standard library (no scikit-learn, no numpy, no pydantic, no
other triage module), so an app can copy it into its own code base as it is. It rebuilds what
`triage route` trained: TF-IDF over the request text plus a few length features, then a
logistic regression giving the chance that the cheaper model's answer passes. Requests that
score at or above the threshold go to the cheaper model; everything else stays on the
original.

    route = load_route("route.json")              # once, at startup
    model = choose(request_text(messages), route)  # per request

The text must be the last user message, exactly as `triage route` saw it: `request_text`
extracts it from a Messages API `messages` list.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROUTE_SCHEMA_VERSION = 1
# scikit-learn's default word pattern: runs of two or more word characters.
TOKEN_PATTERN = r"(?u)\b\w\w+\b"


def _log_chars(text: str) -> float:
    return math.log1p(len(text))


def _lines(text: str) -> float:
    return float(text.count("\n") + 1) if text else 0.0


def _digit_share(text: str) -> float:
    return sum(ch.isdigit() for ch in text) / len(text) if text else 0.0


# The numeric features a route may use, by the name `route.json` stores them under.
NUMERIC_FEATURES: dict[str, Callable[[str], float]] = {
    "log_chars": _log_chars,
    "lines": _lines,
    "digit_share": _digit_share,
}


@dataclass(frozen=True)
class Route:
    """A trained route: everything `score` needs, read from `route.json`."""

    original_model: str
    candidate_model: str
    threshold: float | None  # None: nothing reached the quality bar, never route
    token_pattern: str
    lowercase: bool
    ngram_range: tuple[int, int]
    sublinear_tf: bool
    terms: Mapping[str, int]  # term -> column
    idf: Sequence[float]
    text_coef: Sequence[float]
    numeric_names: Sequence[str]
    numeric_mean: Sequence[float]
    numeric_scale: Sequence[float]
    numeric_coef: Sequence[float]
    intercept: float


def route_from_dict(data: Mapping[str, Any]) -> Route:
    """Build a `Route` from the parsed JSON of a `route.json` file."""
    if data.get("kind") != "route":
        raise ValueError("not a triage route file (expected kind 'route')")
    if data.get("schema_version") != ROUTE_SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version (this runtime reads {ROUTE_SCHEMA_VERSION})")
    text, numeric = data["text"], data["numeric"]
    terms = list(text["terms"])
    if not len(terms) == len(text["idf"]) == len(text["coef"]):
        raise ValueError("text terms, idf and coef differ in length")
    names = list(numeric["names"])
    unknown = [name for name in names if name not in NUMERIC_FEATURES]
    if unknown:
        raise ValueError(f"unknown numeric features: {', '.join(unknown)}")
    if not len(names) == len(numeric["mean"]) == len(numeric["scale"]) == len(numeric["coef"]):
        raise ValueError("numeric names, mean, scale and coef differ in length")
    low, high = text["ngram_range"]
    threshold = data.get("threshold")
    return Route(
        original_model=str(data["original_model"]),
        candidate_model=str(data["candidate_model"]),
        threshold=None if threshold is None else float(threshold),
        token_pattern=str(text["token_pattern"]),
        lowercase=bool(text["lowercase"]),
        ngram_range=(int(low), int(high)),
        sublinear_tf=bool(text["sublinear_tf"]),
        terms={term: i for i, term in enumerate(terms)},
        idf=[float(v) for v in text["idf"]],
        text_coef=[float(v) for v in text["coef"]],
        numeric_names=names,
        numeric_mean=[float(v) for v in numeric["mean"]],
        numeric_scale=[float(v) for v in numeric["scale"]],
        numeric_coef=[float(v) for v in numeric["coef"]],
        intercept=float(data["intercept"]),
    )


def load_route(path: str | Path) -> Route:
    """Read a `route.json` written by `triage route`."""
    return route_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def request_text(messages: Sequence[Mapping[str, Any]]) -> str:
    """The text of the last user message: a string, or its text blocks joined by newlines."""
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = [
                str(block.get("text", ""))
                for block in content
                if isinstance(block, Mapping) and block.get("type") == "text"
            ]
            return "\n".join(parts)
        return ""
    return ""


def _ngrams(text: str, route: Route) -> list[str]:
    """The same terms scikit-learn's TfidfVectorizer(analyzer="word") makes."""
    tokens = re.findall(route.token_pattern, text.lower() if route.lowercase else text)
    low, high = route.ngram_range
    grams: list[str] = []
    for n in range(low, high + 1):
        grams.extend(" ".join(tokens[i : i + n]) for i in range(len(tokens) - n + 1))
    return grams


def decision(text: str, route: Route) -> float:
    """The model's log-odds that the cheaper model passes this request."""
    counts = Counter(g for g in _ngrams(text, route) if g in route.terms)
    weights: dict[int, float] = {}
    for gram, count in counts.items():
        tf = 1.0 + math.log(count) if route.sublinear_tf else float(count)
        col = route.terms[gram]
        weights[col] = tf * route.idf[col]
    norm = math.sqrt(sum(w * w for w in weights.values()))
    z = route.intercept
    if norm > 0:
        z += sum(w / norm * route.text_coef[col] for col, w in weights.items())
    for i, name in enumerate(route.numeric_names):
        value = (NUMERIC_FEATURES[name](text) - route.numeric_mean[i]) / route.numeric_scale[i]
        z += value * route.numeric_coef[i]
    return z


def score(text: str, route: Route) -> float:
    """The chance (0 to 1) that the cheaper model's answer to this request passes."""
    z = decision(text, route)
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def choose(text: str, route: Route) -> str:
    """The model id to send this request to: the cheaper candidate, or the original."""
    if route.threshold is not None and score(text, route) >= route.threshold:
        return route.candidate_model
    return route.original_model
