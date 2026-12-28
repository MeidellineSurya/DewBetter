"""What the MCP server and the public demo may import (scripts/check_boundaries.py,
DECISION_LOG.md D-064, D-071, D-072)."""

from pathlib import Path

import pytest

from scripts.check_boundaries import DEMO, MCP_SERVER, main, violations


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


# --- the public demo ---------------------------------------------------------------------------


def _demo_file(root: Path, source: str) -> list[str]:
    _write(root, "app/demo/x.py", source)
    return violations(DEMO, root)


def test_the_demo_imports_only_what_it_may() -> None:
    assert violations(DEMO) == []


@pytest.mark.parametrize(
    "forbidden",
    [
        "from app.auth.tokens import make_token",  # accounts
        "from app.calendar import google",  # Google
        "from app.agent import loop",  # the planner's agent
        "from app.api import scans",  # the API's routes
        "from app.security.crypto import encrypt",  # the stored notes' encryption
        "from app.models.user import User",  # anyone's data
        "from app.mcp_server import server",  # the MCP server itself, not its checks
    ],
)
def test_the_demo_cant_reach_for_anyones_data(tmp_path: Path, forbidden: str) -> None:
    found = _demo_file(tmp_path, forbidden + "\n")
    assert len(found) == 1
    assert found[0].startswith("app/demo/x.py:1 imports ")
    assert "The public demo takes no accounts" in found[0]
    assert "D-071" in found[0]


def test_the_demo_may_use_the_check_the_photo_reading_and_the_limits(tmp_path: Path) -> None:
    allowed = (
        "from app.mcp_server.checks import check_entries\n"
        "from app.ocr.tesseract import extract_text\n"
        "from app.security.rate_limit import address\n"
        "from app.ingredients.cleanup import Cleanup\n"
    )
    assert _demo_file(tmp_path, allowed) == []


def test_main_checks_a_demo_file_by_the_demos_list(tmp_path: Path) -> None:
    # Allowed in the demo, not in the MCP server: each file is checked by its own folder's list.
    demo = _write(tmp_path, "app/demo/x.py", "from app.ocr.image import prepare_image\n")
    server = _write(tmp_path, "app/mcp_server/y.py", "from app.ocr.image import prepare_image\n")
    assert main([str(demo)], root=tmp_path) == 0
    assert main([str(server)], root=tmp_path) == 1
