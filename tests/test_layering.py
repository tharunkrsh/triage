"""Package layering: imports only point down, so there are no import cycles between packages.

    core (triage/*.py)  <-  ingest  <-  simulate  <-  audit, route  <-  report  <-  cli
    ci                  imports nothing from triage (the GitHub Action runs it by path)

Every import counts, including ones inside functions: a lazy import still couples packages.
"""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "triage"
LAYER = {"core": 0, "ingest": 1, "simulate": 2, "audit": 3, "route": 3, "report": 4, "cli": 5}


def _package(module: str) -> str:
    parts = module.split(".")
    if len(parts) > 1 and (SRC / parts[1]).is_dir():
        return parts[1]
    return "core"


def _imports() -> list[tuple[str, str, str]]:
    """(file, importing package, imported package) for every triage import in src."""
    found = []
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC.parent).with_suffix("")
        here = _package(".".join(rel.parts))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            for name in names:
                if name == "triage" or name.startswith("triage."):
                    found.append((str(rel), here, _package(name)))
    return found


def test_every_package_has_a_layer():
    packages = {p.name for p in SRC.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
    assert packages - {"ci"} <= set(LAYER), "add new packages to LAYER (and this docstring)"


@pytest.mark.parametrize(("file", "here", "there"), _imports())
def test_imports_only_point_down(file, here, there):
    if here == there:
        return
    assert here != "ci", f"{file}: ci must not import triage (the action runs it standalone)"
    assert there != "ci", f"{file}: nothing imports ci"
    assert LAYER[there] < LAYER[here], (
        f"{file}: {here} (layer {LAYER[here]}) imports {there} (layer {LAYER[there]}); "
        "imports must point to a lower layer"
    )
