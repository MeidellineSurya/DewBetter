"""Wishes in the person's own words (app/agent/wishes.py): everything after the model's reading
is code, tested here without a model. The plan starts on Monday 7 December 2026."""

import json
from dataclasses import replace

import httpx2 as httpx
import pytest

from app.agent import wishes
from app.agent.constraints import check, due_days, turns_due
from app.agent.problem import AM, Wishes
from app.agent.suggestions import suggest
from app.agent.tools import PlannerTools
from tests.agent.factories import DAY, draft, every, problem, rule, slots

CREAM = rule("r1", "Barrier cream")  # every evening
SERUM = rule("r2", "Night serum", kind="every_n_days", every=2)
VITAMIN_C = rule("r3", "Vitamin C", when="either")
TONER = rule("r4", "AHA toner", kind="weekdays", weekdays=(0, 3))  # Mondays and Thursdays
WEEK = problem(CREAM, SERUM, VITAMIN_C, TONER)


def wished(week=WEEK, **values) -> object:
    return replace(week, wishes=Wishes(**values))


# --- checking what the model read --------------------------------------------------------------


def wish(words: str, kind: str, product: str = "", days: tuple[str, ...] = ()) -> dict:
    return {"words": words, "kind": kind, "product": product, "days": list(days)}


TEXT = (
    "I'm away Thursday and Friday, keep weekends light. Vitamin C in the morning, "
    "and no serum on Monday. No fragrance please."
)


def test_weekdays_become_this_plans_days_and_products_are_found_by_name() -> None:
    reply = {
        "wishes": [
            wish("I'm away Thursday and Friday", "away", days=("Thursday", "Friday")),
            wish("keep weekends light", "light", days=("Saturday", "Sunday")),
            wish("Vitamin C in the morning", "morning", "vitamin c"),
            wish("no serum on Monday", "not_on", "serum", ("Monday",)),
        ],
        "not_understood": ["No fragrance please"],
    }
    read = wishes.check(reply, WEEK, TEXT)
    assert read.wishes.away == {DAY["Thu"], DAY["Fri"]}
    assert read.wishes.light == {DAY["Sat"], DAY["Sun"]}
    assert read.wishes.parts == ((VITAMIN_C.product_id, AM),)
    assert read.wishes.not_on == ((SERUM.product_id, frozenset({DAY["Mon"]})),)
    assert read.unread == ("No fragrance please",)
    assert read.ignored == ()


def test_a_reading_that_isnt_in_their_words_is_dropped() -> None:
    # Copied from the prompt's example, or made up: either way, they didn't write it.
    reply = {"wishes": [wish("off to my sister's", "away", days=("Tuesday",))]}
    read = wishes.check(reply, WEEK, "keep weekends light")
    assert read.wishes.empty and read.unread == ()
    assert len(read.ignored) == 1


def test_what_couldnt_be_fitted_is_shown_only_if_they_wrote_it() -> None:
    # Found in the demo recording: the model copied the prompt's dates into not_understood,
    # and the review listed them under "Couldn't use".
    reply = {
        "wishes": [],
        "not_understood": ["no fragrance", "Thursday 10 Dec, Friday 11 Dec, Monday 14 Dec"],
    }
    read = wishes.check(reply, WEEK, "Keep Wednesday light. No fragrance, please")
    assert read.unread == ("no fragrance",)
    assert read.ignored == ("Thursday 10 Dec, Friday 11 Dec, Monday 14 Dec",)


def test_quotes_are_matched_ignoring_case_and_punctuation() -> None:
    reply = {"wishes": [wish("keep weekends light", "light", days=("Saturday", "Sunday"))]}
    assert wishes.check(reply, WEEK, "Please: KEEP weekends   light!").wishes.light


def test_what_doesnt_fit_is_shown_back_never_guessed() -> None:
    text = (
        "no retinol on Monday, barrier cream in the morning, "
        "away next week, sunscreen at night, make it calm"
    )
    reply = {
        "wishes": [
            # The model's guess that "retinol" is the night serum: the words don't name it.
            wish("no retinol on Monday", "not_on", "Night serum", ("Monday",)),
            wish("barrier cream in the morning", "morning", "Barrier cream"),  # set to evenings
            # Names no day. D-068 dropped a fix that let a day elsewhere in the sentence count:
            # with "Monday" earlier in this one, it made these away days.
            wish("away next week", "away", days=("Monday", "Tuesday")),
            wish("sunscreen at night", "evening", "Sunscreen"),  # not one of theirs
            wish("make it calm", "calm"),  # not a kind
        ]
    }
    read = wishes.check(reply, WEEK, text)
    assert read.wishes.empty
    assert read.unread == (
        "no retinol on Monday: no product of yours by that name",
        "barrier cream in the morning: Barrier cream's routine already sets when it's used",
        "away next week: names no day in this plan",
        "sunscreen at night: no product of yours by that name",
        "make it calm",
    )


def test_a_time_word_in_a_products_name_doesnt_name_it() -> None:
    # From D-067: "saturday and sunday night" became the night serum kept off both days.
    text = "can u make saturday and sunday night as simple as possible"
    reply = {"wishes": [wish(text, "not_on", "Night serum", ("Saturday", "Sunday"))]}
    read = wishes.check(reply, WEEK, text)
    assert read.wishes.empty
    assert read.unread == (f"{text}: no product of yours by that name",)
    # Its other word still names it, and so does a name that is only time words.
    serum = wish("no night serum on Monday", "not_on", "Night serum", ("Monday",))
    assert wishes.check({"wishes": [serum]}, WEEK, "no night serum on Monday").wishes.not_on
    assert wishes._names("the day stuff", "Day") and not wishes._names("every day", "Day cream")


def test_a_malformed_reply_reads_as_nothing() -> None:
    assert wishes.check({"wishes": "Thursday"}, WEEK, "away Thursday").wishes.empty
    assert wishes.check({"wishes": ["Thursday", 3]}, WEEK, "away Thursday").wishes.empty


# --- applying them -----------------------------------------------------------------------------


def test_nothing_is_due_on_away_days() -> None:
    week = wished(away=frozenset({DAY["Thu"], DAY["Fri"], DAY["Sat"]}))
    assert DAY["Thu"] not in due_days(week, CREAM)
    assert turns_due(week, SERUM) == 3  # Mon, Wed, Sun
    away_week = every("pm") - slots("Thu pm", "Fri pm", "Sat pm")
    assert [i for i in check(week, draft(r1=away_week)) if i.rule == "r1"] == []
    assert [i.code for i in check(week, draft(r1=every("pm"))) if i.rule == "r1"] == ["away"] * 3


TWICE = rule("r2", "Night serum", kind="times_per_week", times=2)  # a choice of days


def test_suggestions_keep_a_morning_wish_and_light_days() -> None:
    week = wished(parts=((VITAMIN_C.product_id, AM),), light=frozenset({DAY["Mon"]}))
    vitamin_c = suggest(week, draft(), VITAMIN_C).options[0]
    assert {s.part for s in vitamin_c.slots} == {AM}
    serum = suggest(replace(week, rules=(CREAM, TWICE)), draft(), TWICE).options[0]
    assert DAY["Mon"] not in {s.day for s in serum.slots}


def test_every_other_day_can_still_fall_on_a_light_day_when_nothing_else_fits() -> None:
    week = wished(light=frozenset({DAY["Mon"]}))
    # Four turns in seven days, two apart, can only be Mon, Wed, Fri and Sun.
    [miss] = wishes.misses(week, draft(r2=slots("Mon pm", "Wed pm", "Fri pm", "Sun pm")))
    assert not miss.avoidable
    assert miss.text.endswith("(no other days fit its rules)")


def test_a_wish_another_option_would_keep_blocks_finishing() -> None:
    week = replace(WEEK, rules=(CREAM, TWICE), wishes=Wishes(light=frozenset({DAY["Mon"]})))
    tools = PlannerTools(week)
    tools.call("schedule", {"rule": "r1", "slots": [str(s) for s in every("pm")]})
    tools.call("schedule", {"rule": "r2", "slots": ["2026-12-07 pm", "2026-12-10 pm"]})

    result = tools.call("check_plan", {})
    assert result["problems"] == ["Night serum is on Monday, which you wanted light"]
    # Only Monday moves, to Sunday, the furthest from Thursday; Thursday stays.
    assert result["next"] == [
        "Call unschedule with rule r2 and slots ['2026-12-07 pm'], then schedule with rule r2 "
        "and slots ['2026-12-13 pm']."
    ]
    assert tools.call("finish", {})["ok"] is False

    tools.call("unschedule", {"rule": "r2", "slots": ["2026-12-07 pm"]})
    tools.call("schedule", {"rule": "r2", "slots": ["2026-12-13 pm"]})
    assert tools.call("finish", {})["ok"] is True


def test_wishes_a_rule_wont_allow_are_explained_not_blocking() -> None:
    week = wished(not_on=((TONER.product_id, frozenset({DAY["Mon"]})),))
    plan = draft(r4=slots("Mon pm", "Thu pm"))
    [miss] = wishes.misses(week, plan)
    assert not miss.avoidable
    assert miss.text == (
        "AHA toner is on Monday, which you asked to keep it off (it's due on Mon, Thu, evenings)"
    )


def test_a_daily_product_on_a_light_day_isnt_a_miss() -> None:
    week = wished(light=frozenset({DAY["Sat"]}))
    assert wishes.misses(week, draft(r1=every("pm"))) == []


# --- saying it back, and storing it ------------------------------------------------------------


def test_the_wishes_in_plain_words() -> None:
    read = wishes.ReadWishes(
        Wishes(
            away=frozenset({DAY["Thu"], DAY["Fri"], DAY["Sat"]}),
            light=frozenset({DAY["Sun"]}),
            parts=((VITAMIN_C.product_id, AM),),
            not_on=((SERUM.product_id, frozenset({DAY["Mon"]})),),
        )
    )
    assert wishes.labels(WEEK, read.wishes) == [
        "Away Thursday, Friday and Saturday: no sessions then",
        "Keep Sunday light",
        "Vitamin C in the mornings",
        "Night serum not on Monday",
    ]
    assert wishes.from_json(wishes.to_json(read)) == read


# --- the model's part --------------------------------------------------------------------------


@pytest.fixture
def reply(monkeypatch: pytest.MonkeyPatch):
    sent = []

    def use(content: str):
        def handle(request: httpx.Request) -> httpx.Response:
            sent.append(json.loads(request.content))
            return httpx.Response(200, json={"message": {"content": content}})

        monkeypatch.setattr(wishes, "transport", httpx.MockTransport(handle))
        return sent

    return use


def test_the_model_is_asked_for_the_schema_with_the_products_and_days(reply) -> None:
    sent = reply(json.dumps({"wishes": [wish("keep saturday light", "light", days=("Saturday",))]}))
    answer = wishes.ask_model("keep saturday light", WEEK, "test-model")
    assert answer["wishes"][0]["days"] == ["Saturday"]
    request = sent[0]
    assert request["format"] == wishes.SCHEMA
    assert request["options"]["temperature"] == 0
    question = request["messages"][1]["content"]
    assert "Barrier cream" in question and "Monday 7 Dec" in question
    assert question.endswith("What they want: keep saturday light")


def test_a_reply_that_isnt_json_is_an_error(reply) -> None:
    reply("Sure! Here are the wishes")
    with pytest.raises(ValueError):
        wishes.ask_model("keep saturday light", WEEK, "test-model")
