"""Pydantic v2 schemas for `triage route`: its held-out metrics and the `route.json` envelope.

`route.json` is versioned like the other JSON files (`schema_version`, `kind`,
`triage_version`). The pure-Python runtime (`triage.route.runtime`) reads the same file
without pydantic; `load_route_file` here is the validated, typed read.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from triage import __version__
from triage.route.data import LabelCounts
from triage.route.runtime import NUMERIC_FEATURES, ROUTE_SCHEMA_VERSION, TOKEN_PATTERN
from triage.simulate.models import USD, WilsonInterval

ROUTE_JSON = "route.json"


def _now() -> datetime:
    return datetime.now(UTC)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --------------------------------------------------------------------------- metrics


class RouteCost(_Strict):
    """Cost per 1,000 requests, from the requests whose costs are both known."""

    priced: int = Field(ge=0)  # requests with both costs known
    original_per_1k: USD  # every request on the original model
    routed_per_1k: USD  # routed requests on the candidate, the rest on the original
    saving_share: float | None  # 1 - routed / original; None when the original costs 0


class OperatingPoint(_Strict):
    """One way of routing, measured on requests the router never trained on.

    `quality` counts a request as passing when it stayed on the original model (the original
    is the reference answer) or went to the candidate and the candidate passed.
    """

    routed: int = Field(ge=0)
    n: int = Field(ge=0)
    share_routed: float
    quality: WilsonInterval
    cost: RouteCost | None = None


class CurvePoint(_Strict):
    threshold: float
    share_routed: float
    quality: float


class SignalCheck(_Strict):
    """Did the router learn anything, or would sending the same share at random do as well?

    Routed quality counts every request kept on the original as a pass, so even a router
    with no skill clears a bar by routing a small enough slice. The no-skill baseline is
    random routing at the router's held-out share; the test asks how likely so few routed
    failures would be if the routed requests were a random draw.
    """

    auc: float | None  # held-out ranking of passes above failures: 0.5 = guessing, 1 = perfect
    random_quality: float  # expected quality of sending the same share at random
    p_value: float | None  # one-sided hypergeometric test; None when nothing is routed
    learned: bool  # p_value below the significance level


class RouteMetrics(_Strict):
    """Stratified cross-validation results: every figure is on held-out requests."""

    folds: int
    seed: int
    min_quality: float
    fold_thresholds: list[float | None]  # each chosen on its own training folds only
    point: OperatingPoint  # the router, each fold at its own threshold
    oracle: OperatingPoint  # a perfect router: exactly the requests the candidate passes
    route_all: OperatingPoint  # every request to the candidate
    curve: list[CurvePoint]  # one fixed threshold for all held-out requests
    signal: SignalCheck  # the router against random routing at the same share


# --------------------------------------------------------------------------- route.json


class TextFeatures(_Strict):
    """TF-IDF of the last user message: sublinear tf, smoothed idf, l2-normalised rows."""

    token_pattern: str = TOKEN_PATTERN
    lowercase: bool = True
    ngram_range: tuple[int, int] = (1, 2)
    sublinear_tf: bool = True
    min_df: int = 2
    max_features: int
    terms: list[str]  # column order
    idf: list[float]
    coef: list[float]

    @model_validator(mode="after")
    def _same_length(self) -> TextFeatures:
        if not len(self.terms) == len(self.idf) == len(self.coef):
            raise ValueError("terms, idf and coef must have the same length")
        return self


class NumericFeatures(_Strict):
    """Length and structure features, standardised as (value - mean) / scale."""

    names: list[str]
    mean: list[float]
    scale: list[float]
    coef: list[float]

    @model_validator(mode="after")
    def _known(self) -> NumericFeatures:
        if not len(self.names) == len(self.mean) == len(self.scale) == len(self.coef):
            raise ValueError("names, mean, scale and coef must have the same length")
        unknown = [n for n in self.names if n not in NUMERIC_FEATURES]
        if unknown:
            raise ValueError(f"unknown numeric features: {', '.join(unknown)}")
        return self


# What `route.json` recommends, and why. Every "keep" ships no threshold (never route).
Decision = Literal[
    "route",  # a learned signal, and the shipped router routes some requests
    "route_all",  # no learned signal, but sending everything clears the bar
    "keep_no_threshold",  # held out, no fold's threshold routed anything
    "keep_no_signal",  # held-out routing was no better than random routing
    "keep_shipped_none",  # a signal held out, but the router fitted on all data routes nothing
]
KEEPS = ("keep_no_threshold", "keep_no_signal", "keep_shipped_none")


class ShippedRouting(_Strict):
    """What the shipped `route.json` does to the labelled requests it was fitted on."""

    routed: int = Field(ge=0)
    n: int = Field(ge=0)

    @property
    def share_routed(self) -> float:
        return self.routed / self.n if self.n else 0.0


class RouteEnvelope(_Strict):
    schema_version: Literal[1] = ROUTE_SCHEMA_VERSION
    kind: Literal["route"] = "route"
    triage_version: str = __version__
    source: str  # the simulate run folder
    generated_at: AwareDatetime = Field(default_factory=_now)
    feature: str | None
    prompt_version: str | None
    original_model: str
    candidate_model: str
    decision: Decision
    # Route when the score is at least this; None when no threshold reached the bar.
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    text: TextFeatures
    numeric: NumericFeatures
    intercept: float
    labels: LabelCounts
    cv: RouteMetrics
    shipped: ShippedRouting

    @model_validator(mode="after")
    def _decision_matches_threshold(self) -> RouteEnvelope:
        """The recommendation and the shipped file can never disagree."""
        if self.decision in KEEPS:
            ok = self.threshold is None and self.shipped.routed == 0
        elif self.decision == "route_all":
            ok = self.threshold == 0.0 and self.shipped.routed == self.shipped.n
        else:
            ok = self.threshold is not None and self.shipped.routed > 0
        if not ok:
            raise ValueError(
                f"decision {self.decision!r} disagrees with threshold {self.threshold} "
                f"routing {self.shipped.routed} of {self.shipped.n} labelled requests"
            )
        return self


def write_route_json(envelope: RouteEnvelope, out_dir: Path) -> Path:
    """Write `out_dir/route.json` and return its path."""
    path = out_dir / ROUTE_JSON
    path.write_text(envelope.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_route_file(path: Path) -> RouteEnvelope:
    """Read and validate a `route.json` file, or a directory holding one."""
    path = Path(path).expanduser()
    if path.is_dir():
        path = path / ROUTE_JSON
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ValueError(f"no route.json at {path}") from exc
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    try:
        return RouteEnvelope.model_validate_json(text)
    except ValidationError as exc:
        problems = {str(err["loc"][0]) for err in exc.errors() if err["loc"]}
        if "kind" in problems:
            hint = "expected kind 'route'"
        elif "schema_version" in problems:
            hint = f"unsupported schema_version (this triage reads {ROUTE_SCHEMA_VERSION})"
        else:
            hint = "not a valid route file"
        raise ValueError(f"{path}: {hint}: {exc}") from exc
