"""The OCR-cleanup model's prompt and reply format: shared by training and serving."""

import pytest

from app.ingredients.cleanup_format import (
    MAX_INPUT_CHARS,
    SYSTEM_PROMPT,
    build_messages,
    format_target,
    parse_reply,
)


def test_messages_are_the_system_prompt_then_the_ocr_text() -> None:
    messages = build_messages("INGREDIENTS: Aqua, Glycerin")

    assert messages == [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "INGREDIENTS: Aqua, Glycerin"},
    ]


def test_very_long_ocr_text_is_cut() -> None:
    assert len(build_messages("x" * 10_000)[1]["content"]) == MAX_INPUT_CHARS


def test_a_target_parses_back_to_the_same_list() -> None:
    ingredients = ["Aqua", "Glycérine", 'Parfum "Rose"']

    assert parse_reply(format_target(ingredients)) == ingredients


REPLIES = {
    "plain": ('{"ingredients": ["Aqua", "Glycerin"]}', ["Aqua", "Glycerin"]),
    "with chatter around it": (
        'Here is the list:\n```json\n{"ingredients": ["Aqua"]}\n```',
        ["Aqua"],
    ),
    "blank entries dropped, spaces trimmed": ('{"ingredients": [" Aqua ", "", "  "]}', ["Aqua"]),
    "empty list": ('{"ingredients": []}', []),
    "no JSON at all": ("Aqua, Glycerin", None),
    "broken JSON": ('{"ingredients": ["Aqua", }', None),
    "wrong key": ('{"items": ["Aqua"]}', None),
    "not a list": ('{"ingredients": "Aqua, Glycerin"}', None),
    "not all strings": ('{"ingredients": ["Aqua", 3]}', None),
    "a top-level list": ('["Aqua"]', None),
}


@pytest.mark.parametrize("reply, expected", REPLIES.values(), ids=REPLIES.keys())
def test_parse_reply(reply: str, expected: list[str] | None) -> None:
    assert parse_reply(reply) == expected
