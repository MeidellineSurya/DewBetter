"""The ingredient engine: name matching, never-together rules and personalized flags.

Everything here is deterministic. The same label, profile and ingredient database always
give the same result (DECISION_LOG.md D-025 to D-030).

- names.py       normalize names so a label entry and a database name can be compared
- splitter.py    cut a label's text into ingredient entries (until Phase 7's cleanup model)
- matcher.py     find the database ingredient for each entry: exact, alias, then fuzzy
- rules.toml     the reviewed knowledge: ingredient groups, interactions and flags, cited
- rules.py       read and check rules.toml
- importer.py    load the CosIng snapshot and apply rules.toml to the database
- flags.py       personalized flags for one ingredient list and one skin profile
- conflicts.py   never-together marks between a user's products
- analysis.py    everything above, combined into one result for a scan or product
"""
