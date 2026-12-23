"""The MCP server as a client sees it: what it lists, what a call returns, how it refuses,
and that its own database connection can't write (DECISION_LOG.md D-064).

Talks to the server in-process with the SDK's client. Listing tools, reading the rules and
getting the prompt must not need the database, so those tests give the server a session
factory that fails if it is used.
"""

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from mcp import Client
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.ingredients.rules import get_rules
from app.mcp_server.server import build_server, read_only_engine
from app.schemas.scan import MAX_TYPED_TEXT

TOOLS = {"check_ingredients", "check_pair", "lookup_ingredient"}
TITLES = {rule.code: rule.title for rule in get_rules().flags}


def no_database() -> contextlib.AbstractContextManager[Session]:
    raise AssertionError("this request must not need the database")


def the_test_database(db: Session) -> Callable[[], contextlib.AbstractContextManager[Session]]:
    # The test's own session, left open: the db fixture rolls it back afterwards.
    return lambda: contextlib.nullcontext(db)


def talk(session_factory: Callable, use: Callable[[Client], Awaitable[Any]]) -> Any:
    """Connect a client to a fresh server, run one exchange, and return its result."""
    server = build_server(session_factory)

    async def conversation() -> Any:
        async with Client(server) as client:
            return await use(client)

    return asyncio.run(conversation())


def call(session_factory: Callable, tool: str, arguments: dict) -> Any:
    return talk(session_factory, lambda client: client.call_tool(tool, arguments))


def our_log_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name.startswith("dewbetter")]


# --- what the server offers ------------------------------------------------------------------


def test_three_tools_one_resource_and_one_prompt() -> None:
    tools = talk(no_database, lambda client: client.list_tools()).tools
    resources = talk(no_database, lambda client: client.list_resources()).resources
    prompts = talk(no_database, lambda client: client.list_prompts()).prompts

    assert {tool.name for tool in tools} == TOOLS
    assert [str(resource.uri) for resource in resources] == ["dewbetter://rules"]
    assert [prompt.name for prompt in prompts] == ["review_label"]


def test_every_tool_says_it_only_reads() -> None:
    for tool in talk(no_database, lambda client: client.list_tools()).tools:
        hints = tool.annotations
        assert (
            hints.read_only_hint,
            hints.destructive_hint,
            hints.idempotent_hint,
            hints.open_world_hint,
        ) == (True, False, True, False), tool.name


def test_every_tool_description_explains_itself() -> None:
    """What it does, when to use it, what it doesn't check: a few sentences, not a label."""
    for tool in talk(no_database, lambda client: client.list_tools()).tools:
        description = tool.description or ""
        sentences = re.findall(r"[.!?](?:\s|$)", description)
        assert len(description) >= 200 and len(sentences) >= 3, tool.name
        assert "medical advice" in description.lower(), tool.name


def _resolve(schema: dict, definitions: dict) -> dict:
    if "$ref" in schema:
        return definitions[schema["$ref"].split("/")[-1]]
    return schema


def _unbounded(schema: dict, definitions: dict, name: str) -> list[str]:
    """The parts of an argument with no maximum size (the input audit, D-059)."""
    if "anyOf" in schema:
        return [
            problem
            for variant in schema["anyOf"]
            for problem in _unbounded(variant, definitions, name)
        ]
    schema = _resolve(schema, definitions)
    kind = schema.get("type")
    if kind == "string" and "maxLength" not in schema and "enum" not in schema:
        return [name]
    if kind == "array":
        problems = [] if "maxItems" in schema else [name]
        return problems + _unbounded(schema.get("items", {}), definitions, f"{name}[]")
    return []


def test_every_argument_is_described_and_bounded() -> None:
    problems = []
    for tool in talk(no_database, lambda client: client.list_tools()).tools:
        definitions = tool.input_schema.get("$defs", {})
        for name, schema in tool.input_schema["properties"].items():
            if not schema.get("description"):
                problems.append(f"{tool.name}.{name} has no description")
            for part in _unbounded(schema, definitions, name):
                problems.append(f"{tool.name}.{part} has no maximum")
    assert problems == []


def test_the_rules_resource_lists_every_rule_with_its_sources() -> None:
    [resource] = talk(no_database, lambda client: client.list_resources()).resources
    [content] = talk(no_database, lambda client: client.read_resource("dewbetter://rules")).contents

    assert resource.mime_type == "application/json"
    summary = json.loads(content.text)
    rules = get_rules()
    assert len(summary["groups"]) == len(rules.groups)
    assert len(summary["flags"]) == len(rules.flags)
    assert len(summary["never_together"]) == len(rules.interactions)
    for section in ("groups", "flags", "never_together"):
        for entry in summary[section]:
            assert entry["sources"], (section, entry)
            for source in entry["sources"]:
                assert source["title"] and source["url"].startswith("https://"), source
    assert all(flag["applies_to"] for flag in summary["flags"])
    pairs = {frozenset(rule["between"]) for rule in summary["never_together"]}
    assert frozenset({"retinoid", "exfoliating acid (AHA or BHA)"}) in pairs


def test_the_review_label_prompt_asks_for_the_tools() -> None:
    [prompt] = talk(no_database, lambda client: client.list_prompts()).prompts
    [message] = talk(no_database, lambda client: client.get_prompt("review_label")).messages

    assert not prompt.arguments  # Claude Code prompt arguments can't hold a pasted list
    assert message.role == "user"
    assert "check_ingredients" in message.content.text
    assert "check_pair" in message.content.text
    assert "medical advice" in message.content.text.lower()


# --- calls -----------------------------------------------------------------------------------


@pytest.mark.usefixtures("ingredient_db")
def test_a_check_returns_structured_content_and_the_same_json_as_text(db: Session) -> None:
    result = call(
        the_test_database(db),
        "check_ingredients",
        {"ingredients": "Aqua, Retinol, Glycolic Acid, Parfum", "sensitive": True},
    )

    assert result.is_error is False
    assert json.loads(result.content[0].text) == result.structured_content
    titles = [flag["title"] for flag in result.structured_content["flags"]]
    assert TITLES["fragrance_sensitive_skin"] in titles
    [pair] = result.structured_content["never_together"]
    assert pair["ingredients"] == ["Retinol", "Glycolic Acid"]


@pytest.mark.usefixtures("ingredient_db")
def test_profile_arguments_arrive_as_dewbetters_own_choices(db: Session) -> None:
    result = call(
        the_test_database(db),
        "check_ingredients",
        {"ingredients": "Glycolic Acid", "skin_type": "dry", "concerns": ["acne"]},
    )

    mild = next(
        flag
        for flag in result.structured_content["flags"]
        if flag["title"] == TITLES["exfoliant_choose_mild"]
    )
    assert mild["shown_because"]["skin_type"] == "dry"
    assert mild["shown_because"]["concerns"] == ["acne"]


@pytest.mark.usefixtures("ingredient_db")
def test_lookup_and_pair_over_the_protocol(db: Session) -> None:
    detail = call(the_test_database(db), "lookup_ingredient", {"name": "niacinamide"})
    pair = call(the_test_database(db), "check_pair", {"first": "Retinol", "second": "Lactic Acid"})

    assert detail.is_error is False
    assert detail.structured_content["inci_name"] == "NIACINAMIDE"
    assert "id" not in detail.structured_content
    [finding] = pair.structured_content["never_together"]
    assert finding["ingredients"] == ["Retinol", "Lactic Acid"]


@pytest.mark.usefixtures("ingredient_db")
def test_an_unknown_name_is_an_error_in_our_words(db: Session) -> None:
    result = call(the_test_database(db), "lookup_ingredient", {"name": "Unicorn Tears"})

    assert result.is_error is True
    message = result.content[0].text
    assert "No ingredient in DewBetter's database matches that name" in message
    assert "Unicorn" not in message


@pytest.mark.usefixtures("ingredient_db")
def test_text_with_no_ingredients_is_an_error_in_our_words(db: Session) -> None:
    result = call(the_test_database(db), "check_ingredients", {"ingredients": " , ; "})

    assert result.is_error is True
    assert "No ingredients were found" in result.content[0].text


BAD_ARGUMENTS = {
    "empty text": ("check_ingredients", {"ingredients": ""}),
    "text over the limit": ("check_ingredients", {"ingredients": "a" * (MAX_TYPED_TEXT + 1)}),
    "unknown skin type": ("check_ingredients", {"ingredients": "Aqua", "skin_type": "purple"}),
    "unknown concern": ("check_ingredients", {"ingredients": "Aqua", "concerns": ["wrinkles!"]}),
    "too many concerns": ("check_ingredients", {"ingredients": "Aqua", "concerns": ["acne"] * 21}),
    "too many avoided names": ("check_ingredients", {"ingredients": "Aqua", "avoid": ["x"] * 101}),
    "an avoided name too long": (
        "check_ingredients",
        {"ingredients": "Aqua", "avoid": ["a" * 201]},
    ),
    "second list too long": ("check_pair", {"first": "Aqua", "second": "a" * (MAX_TYPED_TEXT + 1)}),
    "a name too long": ("lookup_ingredient", {"name": "a" * 201}),
    "no name": ("lookup_ingredient", {}),
}


@pytest.mark.parametrize("tool, arguments", BAD_ARGUMENTS.values(), ids=BAD_ARGUMENTS.keys())
def test_bad_arguments_are_refused_before_the_database(tool: str, arguments: dict) -> None:
    result = call(no_database, tool, arguments)

    assert result.is_error is True
    # The SDK's validation message, not no_database's AssertionError.
    assert "validation error" in result.content[0].text


def test_an_unreachable_database_is_reported_without_details(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    nowhere = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/nothing")
    try:
        result = call(lambda: Session(bind=nowhere), "check_ingredients", {"ingredients": "Parfum"})
    finally:
        nowhere.dispose()

    assert result.is_error is True
    message = result.content[0].text
    assert "isn't reachable" in message
    assert "127.0.0.1" not in message and "Parfum" not in message
    assert not any("127.0.0.1" in line or "Parfum" in line for line in our_log_lines(caplog))


@pytest.mark.usefixtures("ingredient_db")
def test_the_log_line_holds_no_ingredients_or_profile(
    db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    call(
        the_test_database(db),
        "check_ingredients",
        {"ingredients": "Aqua, Parfum", "skin_type": "combination", "avoid": ["Fragrance"]},
    )

    lines = our_log_lines(caplog)
    assert any("check_ingredients" in line for line in lines)
    for private in ("Aqua", "Parfum", "Fragrance", "combination"):
        assert not any(private in line for line in lines), private


# --- the server's own connection -------------------------------------------------------------

WRITES = {
    "insert": "INSERT INTO ingredient_interactions DEFAULT VALUES",
    "update": "UPDATE ingredients SET inci_name = inci_name WHERE false",
    "delete": "DELETE FROM ingredients WHERE false",
    "create table": "CREATE TABLE mcp_must_not_exist (id integer)",
}


@pytest.mark.parametrize("statement", WRITES.values(), ids=WRITES.keys())
def test_the_servers_connection_refuses_writes(migrated_engine: Engine, statement: str) -> None:
    """Annotations are only hints to the client; Postgres itself enforces read-only."""
    engine = read_only_engine(migrated_engine.url.render_as_string(hide_password=False))
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM ingredients")).scalar() >= 0
            with pytest.raises(DBAPIError, match="read-only transaction"):
                connection.execute(text(statement))
    finally:
        engine.dispose()
