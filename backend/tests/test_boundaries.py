"""What the MCP server may import (scripts/check_boundaries.py, DECISION_LOG.md D-064, D-072)."""

from pathlib import Path

from scripts.check_boundaries import MCP_SERVER, main, violations


def _write(root: Path, relative: str, source: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    return path


def _server_file(root: Path, source: str) -> list[str]:
    _write(root, "app/mcp_server/x.py", source)
    return violations(MCP_SERVER, root)


def test_the_mcp_server_imports_only_what_it_may() -> None:
    assert violations(MCP_SERVER) == []


def test_a_forbidden_import_names_its_line_and_decision(tmp_path: Path) -> None:
    found = _server_file(tmp_path, "import os\n\nfrom app.auth.tokens import make_token\n")
    assert len(found) == 1
    assert found[0].startswith("app/mcp_server/x.py:3 imports app.auth.tokens.make_token.")
    assert "D-064" in found[0]


def test_an_import_inside_a_function_is_checked(tmp_path: Path) -> None:
    found = _server_file(tmp_path, "def f():\n    import app.calendar.google\n")
    assert len(found) == 1
    assert ":2 imports app.calendar.google" in found[0]


def test_a_relative_import_that_leaves_the_folder_is_checked(tmp_path: Path) -> None:
    found = _server_file(tmp_path, "from .. import auth\n")
    assert len(found) == 1
    assert "imports app.auth" in found[0]


def test_only_the_ingredient_models_may_come_from_app_models(tmp_path: Path) -> None:
    found = _server_file(tmp_path, "from app.models import Ingredient, User\n")
    assert len(found) == 1
    assert "imports app.models.User" in found[0]


def test_a_package_taken_from_app_is_checked(tmp_path: Path) -> None:
    found = _server_file(tmp_path, "from app import api\n")
    assert len(found) == 1
    assert "imports app.api" in found[0]


def test_imports_outside_app_are_not_checked(tmp_path: Path) -> None:
    assert _server_file(tmp_path, "import sqlalchemy\nfrom mcp.server import FastMCP\n") == []


def test_main_checks_only_files_in_a_boundary(tmp_path: Path) -> None:
    inside = _write(tmp_path, "app/mcp_server/x.py", "from app.auth import tokens\n")
    outside = _write(tmp_path, "app/api/y.py", "from app.auth import tokens\n")
    assert main([str(outside)], root=tmp_path) == 0
    assert main([str(inside)], root=tmp_path) == 1
    assert main([], root=tmp_path) == 1
