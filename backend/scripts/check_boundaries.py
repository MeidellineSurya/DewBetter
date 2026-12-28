"""What a part of the backend may import, checked (DECISION_LOG.md D-072).

The MCP server is read-only and holds no one's data (D-064), and the public demo takes no
accounts and keeps nothing a visitor sends (D-071). Postgres keeps both read-only promises;
this keeps their code from reaching for accounts, Google, the planner or the API in the first
place. Each boundary is an allowlist: an import of `app` code passes only if it's listed.
Only direct imports are checked, wherever they are in a file, including inside functions.

Run from backend/: `python scripts/check_boundaries.py` checks every boundary; given file paths,
it checks just those that lie inside one. tests/test_boundaries.py runs it in CI.
"""

import ast
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Boundary:
    folder: str  # relative to backend/
    decision: str
    why: str
    allowed: tuple[str, ...]  # dotted prefixes, matched whole parts at a time
    allowed_names: dict[str, frozenset[str]] = field(default_factory=dict)  # module: names
    instead: str = "Move what it needs into app/ingredients/"  # what to do, in the message


MCP_SERVER = Boundary(
    folder="app/mcp_server",
    decision="D-064",
    why="is read-only and holds no one's data",
    allowed=(
        "app.config",
        "app.ingredients",
        "app.mcp_server",
        "app.models.choices",
        "app.models.ingredient",
        "app.schemas.scan",
    ),
    allowed_names={"app.models": frozenset({"Ingredient", "IngredientInteraction"})},
)

# The demo reuses the ingredient check, the photo reading and the API's limits, and nothing
# that holds or reaches anyone's data: no accounts, Google, agent, planner, API routes,
# encryption, or models beyond the shared choices. Its database role is read-only as well.
DEMO = Boundary(
    folder="app/demo",
    decision="D-071",
    why="takes no accounts and keeps nothing a visitor sends",
    allowed=(
        "app.config",
        "app.db",
        "app.demo",
        "app.ingredients",
        "app.mcp_server.checks",
        "app.models.choices",
        "app.ocr",
        "app.schemas.scan",
        "app.security.middleware",
        "app.security.rate_limit",
    ),
    instead="Reuse the ingredient check, the photo reading or the limits it already imports",
)

BOUNDARIES: tuple[Boundary, ...] = (MCP_SERVER, DEMO)

# How a message names each boundary's folder.
_NAMES = {"app/mcp_server": "The MCP server", "app/demo": "The public demo"}


def _module_name(path: Path, root: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _package(path: Path, root: Path) -> str:
    name = _module_name(path, root)
    return name if path.name == "__init__.py" else name.rpartition(".")[0]


def _imports(tree: ast.AST, package: str) -> Iterator[tuple[int, str, str | None]]:
    """(line, module, name) for every import; name is None for a plain `import a.b`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, None
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                base = package.split(".")[: len(package.split(".")) - (node.level - 1)]
                module = ".".join([*base, module] if module else base)
            for alias in node.names:
                yield node.lineno, module, alias.name


def _within(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == prefix or name.startswith(prefix + ".") for prefix in prefixes)


def _message(boundary: Boundary, where: str, imported: str) -> str:
    names = "".join(
        f" and {', '.join(sorted(allowed))} from {module}"
        for module, allowed in boundary.allowed_names.items()
    )
    return (
        f"{where} imports {imported}. {_NAMES.get(boundary.folder, boundary.folder)} "
        f"{boundary.why} (DECISION_LOG.md {boundary.decision}), so it may import only "
        f"{', '.join(boundary.allowed)}{names}. {boundary.instead}, "
        "or widen the list in scripts/check_boundaries.py with a reason."
    )


def _file_violations(path: Path, boundary: Boundary, root: Path) -> list[tuple[str, int, str]]:
    tree = ast.parse(path.read_text(), filename=str(path))
    found = []
    for line, module, name in _imports(tree, _package(path, root)):
        if module != "app" and not module.startswith("app."):
            continue
        imported = module if name in (None, "*") else f"{module}.{name}"
        if _within(imported, boundary.allowed):
            continue
        if name in boundary.allowed_names.get(module, frozenset()):
            continue
        found.append((path.relative_to(root).as_posix(), line, imported))
    return found


def _messages(boundary: Boundary, found: list[tuple[str, int, str]]) -> list[str]:
    return [_message(boundary, f"{where}:{line}", name) for where, line, name in sorted(found)]


def violations(boundary: Boundary, root: Path = BACKEND) -> list[str]:
    """Every import under the boundary's folder that its allowlist doesn't cover."""
    root = root.resolve()
    found = []
    for path in sorted((root / boundary.folder).rglob("*.py")):
        found += _file_violations(path, boundary, root)
    return _messages(boundary, found)


def main(argv: list[str] | None = None, root: Path = BACKEND) -> int:
    paths = sys.argv[1:] if argv is None else argv
    root = root.resolve()
    messages = []
    for boundary in BOUNDARIES:
        if not paths:
            messages += violations(boundary, root)
            continue
        folder = (root / boundary.folder).resolve()
        found = []
        for given in paths:
            path = Path(given).resolve()
            if path.suffix == ".py" and path.is_file() and path.is_relative_to(folder):
                found += _file_violations(path, boundary, root)
        messages += _messages(boundary, found)
    for message in messages:
        print(message, file=sys.stderr)
    return 1 if messages else 0


if __name__ == "__main__":
    sys.exit(main())
