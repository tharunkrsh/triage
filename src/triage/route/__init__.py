"""The learned router: send each request to the cheaper model only when it is likely to pass.

`triage route` trains it from a simulate run (`triage.route.fit` and `triage.route.evaluate`
need the optional `triage[route]` extra, scikit-learn). Using the result needs nothing extra:
`load_route` and `choose` below are pure Python (`triage.route.runtime`).
"""

from triage.route.runtime import Route, choose, load_route, request_text, score

__all__ = ["Route", "choose", "load_route", "request_text", "score"]
