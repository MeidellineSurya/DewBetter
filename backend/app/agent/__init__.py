"""The routine planner (Phase 10): a ReAct-style agent that plans a week of skincare sessions.

problem.py      the week to plan and a draft plan, as plain data
constraints.py  the rules a plan must keep, checked in code (no model involved)
suggestions.py  ways a product could fit the week, and free times on a busy day
questions.py    questions for the person when a rule can't be kept
tools.py        what the model may call, each checked before it changes the draft
loop.py         the agent loop: ask the model, run the tool it picked, record the step
rules_planner.py the same tools driven by plain rules, used when the model fails
planning.py     plans in the database: drafting, answers, approval, copying to Google
"""
