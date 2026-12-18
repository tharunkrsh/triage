"""Train the router with scikit-learn (the optional `triage[route]` extra) and export it.

Features: TF-IDF of the last user message (word 1-2 grams, sublinear tf, terms in at least 2
requests, at most `MAX_TERMS` of them) next to standardised length and structure features
(`runtime.NUMERIC_FEATURES`). Model: logistic regression with balanced class weights, so the
rarer outcome still counts. `export` turns a fitted router into plain lists that the
pure-Python runtime scores identically.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from triage.route.models import NumericFeatures, TextFeatures
from triage.route.runtime import NUMERIC_FEATURES, TOKEN_PATTERN

MAX_TERMS = 2000
MIN_DF = 2
NGRAMS = (1, 2)


class RouteError(ValueError):
    """The data can't train a router (for example no term appears in two requests)."""


def numeric_matrix(texts: Sequence[str]) -> np.ndarray:
    return np.array(
        [[feature(t) for feature in NUMERIC_FEATURES.values()] for t in texts], dtype=np.float64
    ).reshape(len(texts), len(NUMERIC_FEATURES))


@dataclass
class FittedRouter:
    vectorizer: TfidfVectorizer
    scaler: StandardScaler
    model: LogisticRegression

    def matrix(self, texts: Sequence[str]) -> sparse.csr_matrix:
        text = self.vectorizer.transform(list(texts))
        numeric = sparse.csr_matrix(self.scaler.transform(numeric_matrix(texts)))
        return sparse.hstack([text, numeric], format="csr")

    def scores(self, texts: Sequence[str]) -> np.ndarray:
        """The chance that the candidate passes each request."""
        if not texts:
            return np.zeros(0)
        return self.model.predict_proba(self.matrix(texts))[:, 1]


def fit_router(texts: Sequence[str], passed: Sequence[bool], *, seed: int) -> FittedRouter:
    """Fit features and model on these requests only."""
    labels = np.asarray(passed, dtype=int)
    if len(set(labels.tolist())) < 2:
        raise RouteError("a router needs requests that pass and requests that fail")
    vectorizer = TfidfVectorizer(
        lowercase=True,
        token_pattern=TOKEN_PATTERN,
        ngram_range=NGRAMS,
        sublinear_tf=True,
        min_df=MIN_DF,
        max_features=MAX_TERMS,
        dtype=np.float64,
    )
    try:
        text = vectorizer.fit_transform(list(texts))
    except ValueError as exc:  # "After pruning, no terms remain" and friends
        raise RouteError(f"cannot build a vocabulary from the request text: {exc}") from exc
    scaler = StandardScaler().fit(numeric_matrix(texts))
    features = sparse.hstack(
        [text, sparse.csr_matrix(scaler.transform(numeric_matrix(texts)))], format="csr"
    )
    model = LogisticRegression(
        class_weight="balanced", solver="lbfgs", max_iter=5000, random_state=seed
    )
    model.fit(features, labels)
    return FittedRouter(vectorizer, scaler, model)


def export(fitted: FittedRouter) -> tuple[TextFeatures, NumericFeatures, float]:
    """The fitted router as plain numbers: text features, numeric features, intercept."""
    vocabulary = fitted.vectorizer.vocabulary_
    terms = sorted(vocabulary, key=vocabulary.__getitem__)
    coef = fitted.model.coef_[0]
    n_text = len(terms)
    text = TextFeatures(
        max_features=MAX_TERMS,
        min_df=MIN_DF,
        ngram_range=NGRAMS,
        terms=terms,
        idf=[float(v) for v in fitted.vectorizer.idf_],
        coef=[float(v) for v in coef[:n_text]],
    )
    numeric = NumericFeatures(
        names=list(NUMERIC_FEATURES),
        mean=[float(v) for v in fitted.scaler.mean_],
        scale=[float(v) for v in fitted.scaler.scale_],
        coef=[float(v) for v in coef[n_text:]],
    )
    return text, numeric, float(fitted.model.intercept_[0])
