"""The AI's test sets and the code that measures them (DECISION_LOG.md D-055, D-062, D-066).

weeks.py and sentences.py hold the planner's 9 test weeks and the 28 wish sentences.
suites.py runs a model on them. gate.py compares a run with a recorded baseline and fails if
the AI got worse; mutants.py breaks the prompts on purpose, to count what the gate catches.

Used by scripts/evaluate_planner.py, scripts/evaluate_wishes.py and the AI quality workflow.
Not part of the app.
"""
