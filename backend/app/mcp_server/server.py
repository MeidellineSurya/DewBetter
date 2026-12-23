"""DewBetter's MCP server: the ingredient checks, read-only, over stdio (DECISION_LOG.md D-064).

What another agent (Claude Code, Claude Desktop) gets:
- tools, which the model decides to call: check_ingredients, check_pair, lookup_ingredient
- a resource, which the app or person attaches: dewbetter://rules, the rules with sources
- a prompt, which the person picks: review_label

Nothing here can change anything. No accounts, no planner, no calendar, no model calls. The
tools are annotated read-only, but annotations are only hints to the client, so the database
connection itself refuses writes (read_only_engine). Run it with scripts/mcp_server.py.

Logs go to stderr, because stdout carries the protocol. They say which tool ran, how it went,
how long it took and how many results it found, never the ingredients or the profile.
"""

import json
import logging
import sys
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.prompts.base import UserMessage
from mcp.types import ToolAnnotations
from pydantic import Field
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.mcp_server import checks
from app.models.choices import SkinConcern, SkinType
from app.schemas.scan import MAX_TYPED_TEXT

logger = logging.getLogger("dewbetter.mcp")

# Every tool only reads, gives the same answer for the same input, and talks to nothing outside
# this machine's database. Hints for the client; the read-only connection is what enforces it.
READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)

DATABASE_UNREACHABLE = (
    "DewBetter's ingredient database isn't reachable. Start Postgres and run the migrations "
    "(see the README), then try again."
)

INSTRUCTIONS = (
    "DewBetter checks skincare ingredient lists against its rules: flags for a skin profile "
    "and never-together pairs, each with cited sources. Results are information to explain, "
    "not medical advice. The server only reads; it stores nothing about the person."
)

# A session per call. Production: a sessionmaker over the read-only engine. Tests: the test's
# own session, wrapped so the server doesn't close it.
SessionFactory = Callable[[], AbstractContextManager[Session]]

# --- arguments, each described and bounded (the same limits as the API) ------------------------

MAX_NAME = 200  # one ingredient name
MAX_AVOID = 100  # names in an avoid list
MAX_CONCERNS = 20

IngredientList = Annotated[
    str,
    Field(
        min_length=1,
        max_length=MAX_TYPED_TEXT,
        description=(
            "An ingredient list as printed on the label, separated by commas, for example "
            "'Aqua, Glycerin, Niacinamide, Parfum'. A leading 'Ingredients:' heading is fine."
        ),
    ),
]
Sensitive = Annotated[
    bool,
    Field(description="True if the person says their skin is sensitive. Default false."),
]
SkinTypeArg = Annotated[
    SkinType | None,
    Field(description="The person's skin type, if they gave one. Leave out if unknown."),
]
Concerns = Annotated[
    tuple[SkinConcern, ...],
    Field(
        max_length=MAX_CONCERNS,
        description="The person's skin concerns, if they gave any. Empty if none.",
    ),
]
Avoid = Annotated[
    tuple[Annotated[str, Field(min_length=1, max_length=MAX_NAME)], ...],
    Field(
        max_length=MAX_AVOID,
        description=(
            "Ingredient names the person avoids, as they wrote them, for example "
            "['Linalool', 'Alcohol Denat.']. Any listed ingredient found is flagged. Empty if none."
        ),
    ),
]


# --- the database ---------------------------------------------------------------------------------


def read_only_engine(url: str | None = None) -> Engine:
    """An engine whose every transaction is read-only: Postgres refuses INSERT, UPDATE and
    DELETE from it, whatever the code above tries."""
    return create_engine(
        url or get_settings().database_url,
        connect_args={"options": "-c default_transaction_read_only=on"},
        pool_pre_ping=True,
    )


# --- the server -----------------------------------------------------------------------------------


def build_server(session_factory: SessionFactory) -> MCPServer:
    # log_level=None: the SDK leaves logging alone; main() sends it to stderr.
    mcp = MCPServer("dewbetter", instructions=INSTRUCTIONS, log_level=None)

    def run(tool: str, check: Callable[[Session], dict[str, Any]]) -> dict[str, Any]:
        """Run one check in its own session, turning failures into messages for the caller.
        The tools are plain functions: the SDK runs them in a worker thread, so a slow first
        match (the matcher indexes about 30,000 names once) doesn't block the server."""
        started = time.monotonic()
        outcome = "error"  # until it succeeds or is refused
        result: dict[str, Any] = {}
        try:
            with session_factory() as db:
                result = check(db)
            outcome = "ok"
            return result
        except checks.CheckError as error:
            outcome = "refused"
            raise ToolError(str(error)) from None
        except SQLAlchemyError as error:
            # The class name only: the message can contain the query and its parameters.
            outcome = f"db_error ({type(error).__name__})"
            raise ToolError(DATABASE_UNREACHABLE) from None
        finally:
            # Counts only, never the ingredients or the profile.
            counts = " ".join(
                f"{key}={len(value)}" for key, value in result.items() if isinstance(value, list)
            )
            ms = (time.monotonic() - started) * 1000
            logger.info("tool=%s outcome=%s ms=%.0f %s", tool, outcome, ms, counts)

    @mcp.tool(name="check_ingredients", title="Check an ingredient list", annotations=READ_ONLY)
    def check_ingredients(
        ingredients: IngredientList,
        sensitive: Sensitive = False,
        skin_type: SkinTypeArg = None,
        concerns: Concerns = (),
        avoid: Avoid = (),
    ) -> dict[str, Any]:
        """Check one skincare product's ingredient list for a person's skin. Returns which
        ingredients DewBetter recognised, the flags that apply to the profile you pass (each
        with its sources) and never-together pairs inside the list. Use it when someone pastes
        or reads out an ingredient list; pass their profile only if they gave it. It doesn't
        compare products (use check_pair), judge concentrations, or give medical advice."""
        return run(
            "check_ingredients",
            lambda db: checks.check_ingredients(
                db,
                ingredients,
                sensitive=sensitive,
                skin_type=skin_type,
                concerns=concerns,
                avoid=avoid,
            ),
        )

    @mcp.tool(name="check_pair", title="Check two products together", annotations=READ_ONLY)
    def check_pair(
        first: Annotated[
            str,
            Field(
                min_length=1,
                max_length=MAX_TYPED_TEXT,
                description="The first product's ingredient list, as printed on its label.",
            ),
        ],
        second: Annotated[
            str,
            Field(
                min_length=1,
                max_length=MAX_TYPED_TEXT,
                description="The second product's ingredient list, as printed on its label.",
            ),
        ],
    ) -> dict[str, Any]:
        """Find never-together pairs between two products: an ingredient in the first and one
        in the second that DewBetter's rules say to keep apart, with the reason and source. Use
        it when someone asks whether two products can be used together. Pairs inside one
        product aren't listed here (check_ingredients covers those), and skin-profile flags
        aren't checked. The answer is information with sources, not medical advice."""
        return run("check_pair", lambda db: checks.check_pair(db, first, second))

    @mcp.tool(name="lookup_ingredient", title="Look up one ingredient", annotations=READ_ONLY)
    def lookup_ingredient(
        name: Annotated[
            str,
            Field(
                min_length=1,
                max_length=MAX_NAME,
                description="One ingredient name, for example 'Niacinamide' or 'Tretinoin'.",
            ),
        ],
        sensitive: Sensitive = False,
        skin_type: SkinTypeArg = None,
        concerns: Concerns = (),
        avoid: Avoid = (),
    ) -> dict[str, Any]:
        """Look up one ingredient: its INCI name, other names, CosIng functions, DewBetter
        groups, the flags it triggers for the profile you pass and the never-together rules
        it is part of, each with sources. Use it when someone asks about a single ingredient.
        Functions are the ingredient's role in a formula as CosIng lists them, not promised
        effects, and the answer is information with sources, not medical advice."""
        return run(
            "lookup_ingredient",
            lambda db: checks.lookup_ingredient(
                db,
                name,
                sensitive=sensitive,
                skin_type=skin_type,
                concerns=concerns,
                avoid=avoid,
            ),
        )

    @mcp.resource(
        "dewbetter://rules",
        name="rules",
        title="DewBetter's rules",
        description=(
            "Every group, flag and never-together rule DewBetter checks, with who sees each "
            "flag and the sources behind each rule."
        ),
        mime_type="application/json",
    )
    def rules() -> str:
        return json.dumps(checks.rules_summary(), indent=2)

    @mcp.prompt(
        name="review_label",
        title="Review a skincare label",
        description="Check a product's ingredient list with DewBetter and explain the results.",
    )
    def review_label() -> list[UserMessage]:
        # No arguments: Claude Code can't take prompt arguments with spaces, and an ingredient
        # list is all spaces. The person pastes the list after the prompt.
        return [
            UserMessage(
                "I'll paste a skincare product's ingredient list after this message. Call the "
                "DewBetter check_ingredients tool on it. If I tell you my skin type, concerns, "
                "whether my skin is sensitive, or ingredients I avoid, pass those too.\n\n"
                "Then explain each flag and each never-together pair in plain words, with its "
                "source, and list anything DewBetter didn't recognise. If I give a second "
                "product, call check_pair on the two lists. Don't add claims the sources don't "
                "make, and don't give medical advice: suggest a dermatologist for that."
            )
        ]

    return mcp


def main() -> None:
    # stderr only: stdout is the protocol channel, and a stray line there breaks the client.
    logging.basicConfig(
        stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(name)s %(message)s"
    )
    session_factory = sessionmaker(bind=read_only_engine(), autoflush=False)
    logger.info("DewBetter MCP server starting (stdio, read-only)")
    build_server(session_factory).run()
