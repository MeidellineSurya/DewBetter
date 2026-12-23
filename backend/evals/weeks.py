"""The planner's 9 test weeks (DECISION_LOG.md D-055). Each week tests one thing: a clash, a busy
evening, history, a week that can't fit. Every planner gets the same weeks, in memory: no
database, Google or API.
"""

from dataclasses import replace
from datetime import datetime, time, timedelta

from app.agent.problem import Problem
from tests.agent.factories import MONDAY, ZONE, busy, clash, problem, rule


def numbered(week: Problem) -> Problem:
    """Give the week's products the keys r1, r2... in order, as the database load does."""
    rules = tuple(replace(r, key=f"r{n}") for n, r in enumerate(week.rules, start=1))
    return replace(week, rules=rules)


def scenarios() -> dict[str, Problem]:
    return {name: numbered(week) for name, week in _weeks().items()}


def _weeks() -> dict[str, Problem]:
    cream = rule("r1", "Barrier cream", position=1)
    serum = rule("r2", "Night serum", kind="every_n_days", every=2)
    toner = rule("r3", "AHA toner", kind="times_per_week", times=3)
    vitamin_c = rule("r1", "Vitamin C", when="am", routine="Morning")
    sunscreen = rule("r2", "Sunscreen", when="am", routine="Morning", position=1)
    retinol = rule("r3", "Retinol", kind="every_n_days", every=3, routine="Evening")
    moisturiser = rule("r4", "Moisturiser", when="both", routine="Evening", position=1)
    either_c = rule("r1", "Vitamin C", when="either")
    retinol_2 = rule("r2", "Retinol", kind="every_n_days", every=2)
    exfoliant = rule("r1", "Exfoliant", kind="weekdays", weekdays=(0, 3))
    yesterday = MONDAY - timedelta(days=1)
    retinol_yesterday = rule("r1", "Retinol", kind="every_n_days", every=2, last_used=yesterday)
    daily_acid = rule("r1", "Glycolic toner")
    daily_retinol = rule("r2", "Retinol cream")
    noon_monday = datetime.combine(MONDAY, time(12, 0), ZONE)
    mask = rule("r5", "Clay mask", kind="times_per_week", times=1, position=2)
    bha = rule("r6", "BHA", kind="times_per_week", times=2, position=3)
    return {
        "board: clash and a full evening": problem(
            cream,
            serum,
            toner,
            clashes=(clash(serum, toner),),
            busy_times=(busy("Thu", "19:00", "23:45"),),
        ),
        "two routines, no calendar": problem(vitamin_c, sunscreen, retinol, moisturiser),
        "either goes clear of a session clash": problem(
            either_c, retinol_2, clashes=(clash(either_c, retinol_2, same_day=False),)
        ),
        "a clash costs a turn": problem(
            exfoliant, retinol_2, clashes=(clash(exfoliant, retinol_2),)
        ),
        "used yesterday": problem(retinol_yesterday, cream),
        "planned at noon": problem(vitamin_c, cream, now=noon_monday),
        "busy, but free nearby": problem(
            cream,
            serum,
            busy_times=(busy("Tue", "21:00", "22:30"), busy("Fri", "20:00", "22:15")),
        ),
        "six products, two clashes, busy": problem(
            vitamin_c,
            sunscreen,
            retinol,
            moisturiser,
            mask,
            bha,
            clashes=(clash(retinol, bha), clash(mask, bha)),
            busy_times=(busy("Wed", "18:00", "23:59"), busy("Sat", "06:00", "10:00")),
        ),
        "two daily products that can't share a day": problem(
            daily_acid, daily_retinol, clashes=(clash(daily_acid, daily_retinol),)
        ),
    }
