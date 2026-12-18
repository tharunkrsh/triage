"""Helpers for the GitHub Action in `action.yml`.

The action runs these modules by file path from its own checkout, so they never import
`triage` itself: `args.py` needs only pydantic (always installed with triage) and
`summary.py` only the standard library.
"""
