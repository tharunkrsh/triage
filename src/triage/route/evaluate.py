"""Honest evaluation of the router: stratified K-fold, threshold chosen without the test fold.

In each outer fold the router is fitted on the training folds only, and its threshold is
chosen on the training folds only, from inner cross-validated scores (each training request
scored by a router that did not see it). Only then is the held-out fold scored and routed.
Every figure in `RouteMetrics` therefore comes from requests the router never trained or
tuned on, including the check against random routing at the same share. The shipped router
repeats the same recipe on all the data; `signal.decide` turns the held-out evidence and the
shipped router into one recommendation, so the report and `route.json` always agree.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from sklearn.model_selection import StratifiedKFold

from triage.route.data import RouteData
from triage.route.fit import RouteError, export, fit_router
from triage.route.models import RouteEnvelope, RouteMetrics, ShippedRouting
from triage.route.policy import (
    curve,
    operating_point,
    oracle,
    pick_threshold,
    route_all,
    route_mask,
)
from triage.route.signal import decide, signal_check

Split = tuple[np.ndarray, np.ndarray]  # (train indices, test indices)


def stratified_splits(passed: Sequence[bool], folds: int, seed: int) -> list[Split]:
    """`folds` stratified splits, fewer when a class is smaller than that."""
    labels = np.asarray(passed, dtype=int)
    smallest = min(int(labels.sum()), int(len(labels) - labels.sum()))
    k = min(folds, smallest)
    if k < 2:
        raise RouteError("cross-validation needs at least 2 passes and 2 failures")
    kfold = StratifiedKFold(n_splits=k, shuffle=True, random_state=seed)
    return list(kfold.split(np.zeros(len(labels)), labels))


def oof_scores(
    texts: Sequence[str], passed: Sequence[bool], *, folds: int, seed: int
) -> list[float]:
    """Each request's score from a router trained without it (cross-validated predictions)."""
    scores = np.zeros(len(texts))
    for train, test in stratified_splits(passed, folds, seed):
        fitted = fit_router([texts[i] for i in train], [passed[i] for i in train], seed=seed)
        scores[test] = fitted.scores([texts[i] for i in test])
    return scores.tolist()


def choose_threshold(
    texts: Sequence[str], passed: Sequence[bool], *, folds: int, seed: int, min_quality: float
) -> float | None:
    """The threshold for a router trained on exactly these requests, chosen from their own
    cross-validated scores (never from the requests it will be tested on)."""
    scores = oof_scores(texts, passed, folds=folds, seed=seed)
    return pick_threshold(scores, passed, min_quality)


@dataclass(frozen=True)
class CrossValidation:
    metrics: RouteMetrics
    scores: list[float]  # each request's held-out score
    routed: list[bool]  # each request's held-out routing decision


def cross_validate(
    data: RouteData,
    *,
    min_quality: float,
    folds: int = 5,
    seed: int = 0,
    splits: Sequence[Split] | None = None,
) -> CrossValidation:
    """Score the whole recipe (fit + threshold choice) on held-out folds.

    `splits` overrides the outer folds (tests pass fixed ones).
    """
    requests = data.requests
    texts = [r.text for r in requests]
    passed = [r.passed for r in requests]
    outer = list(splits) if splits is not None else stratified_splits(passed, folds, seed)
    scores = np.zeros(len(requests))
    routed = np.zeros(len(requests), dtype=bool)
    thresholds: list[float | None] = []
    for train, test in outer:
        train_texts = [texts[i] for i in train]
        train_passed = [passed[i] for i in train]
        threshold = choose_threshold(
            train_texts, train_passed, folds=folds, seed=seed, min_quality=min_quality
        )
        fitted = fit_router(train_texts, train_passed, seed=seed)
        held = fitted.scores([texts[i] for i in test])
        scores[test] = held
        routed[test] = held >= threshold if threshold is not None else False
        thresholds.append(threshold)
    routed_list = routed.tolist()
    score_list = scores.tolist()
    metrics = RouteMetrics(
        folds=len(outer),
        seed=seed,
        min_quality=min_quality,
        fold_thresholds=thresholds,
        point=operating_point(routed_list, requests),
        oracle=oracle(requests),
        route_all=route_all(requests),
        curve=curve(score_list, passed),
        signal=signal_check(score_list, routed_list, passed),
    )
    return CrossValidation(metrics=metrics, scores=score_list, routed=routed_list)


def train_route(
    data: RouteData, *, min_quality: float, folds: int = 5, seed: int = 0, source: str = ""
) -> RouteEnvelope:
    """Evaluate the recipe by cross-validation, then fit the shipped router on everything."""
    texts = [r.text for r in data.requests]
    passed = [r.passed for r in data.requests]
    cv = cross_validate(data, min_quality=min_quality, folds=folds, seed=seed)
    threshold = choose_threshold(texts, passed, folds=folds, seed=seed, min_quality=min_quality)
    fitted = fit_router(texts, passed, seed=seed)
    own_scores = fitted.scores(texts).tolist()  # what route.json scores these requests
    in_sample = route_mask(own_scores, threshold)
    metrics = cv.metrics
    decision, shipped_threshold = decide(
        cv_routed=metrics.point.routed,
        learned=metrics.signal.learned,
        route_all_quality=metrics.route_all.quality.p_hat or 0.0,
        min_quality=min_quality,
        threshold=threshold,
        shipped_routed=sum(in_sample),
    )
    shipped = route_mask(own_scores, shipped_threshold)
    text, numeric, intercept = export(fitted)
    return RouteEnvelope(
        source=source,
        feature=data.feature,
        prompt_version=data.prompt_version,
        original_model=data.original_model,
        candidate_model=data.candidate_model,
        decision=decision,
        threshold=shipped_threshold,
        text=text,
        numeric=numeric,
        intercept=intercept,
        labels=data.counts,
        cv=metrics,
        shipped=ShippedRouting(routed=sum(shipped), n=len(texts)),
    )
