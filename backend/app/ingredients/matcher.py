"""Matching label entries to ingredients in the database (DECISION_LOG.md D-027).

Three steps, in order, for each label entry:
1. exact  - a normalized form of the entry equals an ingredient's INCI name
2. alias  - it equals one of an ingredient's other names (INCI USA name, INN, curated)
3. fuzzy  - for OCR misreads such as "GLYCERlN" or "NIACINAM1DE", in two stages:
   a. retrieve: turn the entry into a vector of its character n-grams (2 and 3 letters)
      and take the 10 database names whose vectors are most similar (cosine similarity).
      All ~32,000 names are compared at once, as one sparse matrix product.
   b. decide: score those 10 by edit similarity, 1 - (Levenshtein distance / length of the
      longer name), and keep the best if it reaches the threshold.

Why two stages: vectors are fast at finding plausible names but poor at judging them;
"FRAGRANCE FREE" is very close to "FRAGRANCE" in n-grams. Edit distance counts the actual
character changes, which is what an OCR error is, but is too slow to run against every
name. Measurements behind both choices: docs/matching-evaluation.md.
"""

import re
import threading
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingredients.names import name_candidates, normalize_name
from app.models import Ingredient
from app.models.choices import MatchMethod

# Character n-grams of 2 and 3 letters, taken within words: "char_wb" pads each word with
# spaces, so the start and end of a word count as n-grams too.
NGRAM_RANGE = (2, 3)
# How many vector-similar names go on to the edit-distance stage.
CANDIDATES_PER_ENTRY = 10
# Entries this short are never fuzzy-matched. "OIL", "EAU" or "CI" with one letter wrong
# is as close to dozens of other names as to the right one.
MIN_FUZZY_LENGTH = 4
# Free-from claims ("FRAGRANCE FREE", "PARABEN-FREE") are never ingredients, and no INCI name
# contains the word FREE. Without this rule "FRAGRANCE FREE" would come close to matching
# FRAGRANCE and put a fragrance warning on a fragrance-free product.
_CLAIM = re.compile(r"\bFREE\b")
# Characters OCR commonly mistakes for each other: digits and the letters they resemble.
# Swapping one for the other costs half an edit, so "RETIN0L" is closer to RETINOL than to
# RETINAL, which is otherwise exactly one edit away too.
_LOOKALIKES = ["0O", "1IL", "5S", "8B", "2Z"]
CONFUSABLE_COST = 0.5
# Every ordered pair of different lookalikes, e.g. ("0", "O") and ("O", "0"), for a quick
# lookup in the inner loop below.
_CONFUSABLE_PAIRS = {(a, b) for group in _LOOKALIKES for a in group for b in group if a != b}


def levenshtein(a: str, b: str) -> float:
    """The cheapest way to turn a into b by inserting, deleting or substituting characters.

    The standard dynamic-programming algorithm, keeping one row of the table at a time.
    Every edit costs 1, except substituting an OCR lookalike, which costs 0.5.
    """
    if len(a) < len(b):
        a, b = b, a
    previous = [float(j) for j in range(len(b) + 1)]
    for i, char_a in enumerate(a, start=1):
        current = [float(i)]
        for j, char_b in enumerate(b, start=1):
            if char_a == char_b:
                substitute = 0.0
            elif (char_a, char_b) in _CONFUSABLE_PAIRS:
                substitute = CONFUSABLE_COST
            else:
                substitute = 1.0
            current.append(
                min(
                    previous[j] + 1,  # delete char_a
                    current[j - 1] + 1,  # insert char_b
                    previous[j - 1] + substitute,
                )
            )
        previous = current
    return previous[-1]


def edit_similarity(a: str, b: str) -> float:
    """1.0 for identical strings, 0.0 when every character has to change."""
    longest = max(len(a), len(b))
    return 1 - levenshtein(a, b) / longest if longest else 1.0


@dataclass(frozen=True)
class IndexedIngredient:
    """What the matcher needs to know about one database ingredient."""

    id: uuid.UUID
    inci_name: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Match:
    ingredient_id: uuid.UUID
    inci_name: str
    method: MatchMethod
    # 1.0 for exact and alias matches; the edit similarity for fuzzy ones.
    score: float
    # The database name that matched: the INCI name, or the alias.
    matched_name: str


class IngredientMatcher:
    def __init__(self, ingredients: Iterable[IndexedIngredient], fuzzy_threshold: float):
        self.fuzzy_threshold = fuzzy_threshold
        self._by_inci: dict[str, IndexedIngredient] = {}
        self._by_alias: dict[str, IndexedIngredient] = {}
        ambiguous_aliases: set[str] = set()

        ingredients = sorted(ingredients, key=lambda i: i.inci_name)  # a stable build order
        for ingredient in ingredients:
            # setdefault: if two INCI names only differ in spacing or case, the first wins.
            self._by_inci.setdefault(normalize_name(ingredient.inci_name), ingredient)
        for ingredient in ingredients:
            for alias in ingredient.aliases:
                key = normalize_name(alias)
                if not key or key in self._by_inci:
                    continue  # an INCI name always wins over another ingredient's alias
                owner = self._by_alias.get(key)
                if owner is not None and owner.id != ingredient.id:
                    ambiguous_aliases.add(key)  # two ingredients claim it: trust neither
                self._by_alias[key] = ingredient
        for key in ambiguous_aliases:
            del self._by_alias[key]
        self.ambiguous_alias_count = len(ambiguous_aliases)

        # Every name the fuzzy step can land on, and which ingredient each belongs to.
        self._names: list[str] = [*self._by_inci, *self._by_alias]
        self._owners: list[IndexedIngredient] = [*self._by_inci.values(), *self._by_alias.values()]
        # use_idf=False: plain n-gram counts, scaled to length 1, so a dot product between two
        # rows is their cosine similarity. Measured better than IDF weighting, which makes
        # rare n-grams, often the ones an OCR error just created, count most.
        self._vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=NGRAM_RANGE,
            lowercase=False,
            use_idf=False,
            dtype=np.float32,
        )
        self._name_vectors = self._vectorizer.fit_transform(self._names) if self._names else None

    def __len__(self) -> int:
        return len(self._by_inci)

    def match(self, raw: str) -> Match | None:
        return self.match_many([raw])[0]

    def match_many(self, raws: Sequence[str]) -> list[Match | None]:
        """Match a whole ingredient list. None where nothing is close enough.

        The whole entry is tried first, exact then alias then fuzzy, and only then its parts
        ("AQUA" and "WATER" in "AQUA/WATER"). Whole-first matters because many INCI names
        contain slashes: an OCR error in "LACTOBACILLUS/PANAX GINSENG ROOT FERMENT FILTRATE"
        should still fuzzy-match that name, not exact-match the part "LACTOBACILLUS".
        """
        candidates = [name_candidates(raw) for raw in raws]
        wholes = [c[:1] for c in candidates]
        parts = [c[1:] for c in candidates]

        results = [self._lookup(whole) for whole in wholes]
        self._fill_with_fuzzy(results, wholes)
        for index, entry_parts in enumerate(parts):
            if results[index] is None:
                results[index] = self._lookup(entry_parts)
        self._fill_with_fuzzy(results, parts)
        return results

    def _lookup(self, candidates: list[str]) -> Match | None:
        for candidate in candidates:  # every candidate as an INCI name first...
            if candidate in self._by_inci:
                return self._found(self._by_inci[candidate], MatchMethod.EXACT, 1.0, candidate)
        for candidate in candidates:  # ...then as an alias
            if candidate in self._by_alias:
                return self._found(self._by_alias[candidate], MatchMethod.ALIAS, 1.0, candidate)
        return None

    def _fill_with_fuzzy(self, results: list[Match | None], candidates: list[list[str]]) -> None:
        """Fuzzy-match every entry still unmatched in `results`, using its `candidates`."""
        # All usable candidates in one batch; owner[i] says which entry query i came from.
        queries: list[str] = []
        owner: list[int] = []
        for index, entry_candidates in enumerate(candidates):
            if results[index] is not None:
                continue
            for candidate in entry_candidates:
                if len(candidate) >= MIN_FUZZY_LENGTH and not _CLAIM.search(candidate):
                    queries.append(candidate)
                    owner.append(index)
        if not queries or not self._names:
            return

        for query, raw_index, name_indexes in zip(
            queries, owner, self._retrieve(queries), strict=True
        ):
            for name_index in name_indexes:
                name = self._names[name_index]
                # The length difference alone bounds the similarity from above, so most
                # candidates are ruled out without computing the full edit distance.
                if 1 - abs(len(query) - len(name)) / max(len(query), len(name)) < (
                    self.fuzzy_threshold
                ):
                    continue
                score = round(edit_similarity(query, name), 4)
                current = results[raw_index]
                if score >= self.fuzzy_threshold and (current is None or score > current.score):
                    results[raw_index] = self._found(
                        self._owners[name_index], MatchMethod.FUZZY, score, name
                    )

    def _retrieve(self, queries: list[str]) -> list[list[int]]:
        """For each query, the indexes of the most vector-similar names, best first."""
        count = min(CANDIDATES_PER_ENTRY, len(self._names))
        top: list[list[int]] = []
        # In chunks: each query's similarities to every name are held as one dense row
        # (32,000 floats), which is fine for a label but not for thousands of queries.
        for start in range(0, len(queries), 256):
            vectors = self._vectorizer.transform(queries[start : start + 256])
            similarities = (vectors @ self._name_vectors.T).toarray()
            # argpartition finds the top `count` without sorting all 32,000; then sort those.
            best = np.argpartition(-similarities, count - 1, axis=1)[:, :count]
            for row, indexes in zip(similarities, best, strict=True):
                top.append(sorted(indexes.tolist(), key=lambda i, row=row: -row[i]))
        return top

    @staticmethod
    def _found(
        ingredient: IndexedIngredient, method: MatchMethod, score: float, name: str
    ) -> Match:
        return Match(ingredient.id, ingredient.inci_name, method, score, name)


# --- one shared matcher per process ------------------------------------------------------------

_lock = threading.Lock()
_cached: tuple[tuple, IngredientMatcher] | None = None


def _table_version(db: Session) -> tuple:
    """Changes whenever ingredients are added, removed or edited."""
    return tuple(db.execute(select(func.count(), func.max(Ingredient.updated_at))).one())


def get_matcher(db: Session) -> IngredientMatcher:
    """The matcher for the current ingredient table, rebuilt only when the table changes.

    Building takes about a second for the full CosIng inventory, so it is done once and
    reused. The version check is one cheap query, and it means reloading the ingredient
    database (scripts/load_ingredients.py) takes effect without restarting the API.
    """
    global _cached
    threshold = get_settings().fuzzy_match_threshold
    version = (*_table_version(db), threshold)
    with _lock:
        if _cached is None or _cached[0] != version:
            rows = db.execute(select(Ingredient.id, Ingredient.inci_name, Ingredient.aliases))
            matcher = IngredientMatcher(
                (IndexedIngredient(id, name, tuple(aliases)) for id, name, aliases in rows),
                fuzzy_threshold=threshold,
            )
            _cached = (version, matcher)
        return _cached[1]
