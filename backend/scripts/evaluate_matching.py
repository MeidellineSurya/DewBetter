"""Measure the fuzzy ingredient matcher, to choose its method and threshold (D-027).

Run from backend/:  .venv/bin/python scripts/evaluate_matching.py [--neural] [--no-ocr]

Builds the matcher from the CosIng snapshot (no database needed), then matches four sets:
  common-synthetic  ~110 everyday label ingredients, each with 1, 2 or 3 OCR-style errors
  random-synthetic  1,000 random CosIng names, with 1, 2 or 3 errors
  common-ocr        the same everyday names drawn as images at three quality levels and
                    read back by Tesseract: real OCR mistakes, not simulated ones
  negatives         label text that is not an ingredient, which should match nothing

For every threshold it reports how many entries got the right ingredient, a wrong one, or
none. --neural also measures a sentence-embedding model (all-MiniLM-L6-v2) in place of
character n-grams; it needs `pip install sentence-transformers`, which the backend itself
doesn't install. Results are written up in docs/matching-evaluation.md.

Everything is seeded, so a rerun gives the same numbers.
"""

import argparse
import random
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.ingredients.importer import (  # noqa: E402
    LoadReport,
    plan_ingredients,
    read_annex_iii,
    read_inventory,
)
from app.ingredients.matcher import (  # noqa: E402
    CANDIDATES_PER_ENTRY,
    IndexedIngredient,
    IngredientMatcher,
)
from app.ingredients.names import normalize_name  # noqa: E402
from app.ingredients.rules import get_rules  # noqa: E402

SEED = 20261105
THRESHOLDS = [round(t, 2) for t in np.arange(0.50, 0.96, 0.05)]

# Everyday label ingredients, as CosIng spells them: humectants, emollients, emulsifiers,
# preservatives, actives, UV filters, surfactants, fragrance allergens, colorants.
COMMON = """
AQUA; GLYCERIN; BUTYLENE GLYCOL; PROPANEDIOL; NIACINAMIDE; DIMETHICONE; CETEARYL ALCOHOL;
CETYL ALCOHOL; STEARYL ALCOHOL; GLYCERYL STEARATE; PEG-100 STEARATE;
CAPRYLIC/CAPRIC TRIGLYCERIDE; ISOPROPYL MYRISTATE; PHENOXYETHANOL; ETHYLHEXYLGLYCERIN;
SODIUM HYALURONATE; HYALURONIC ACID; PANTHENOL; TOCOPHEROL; TOCOPHERYL ACETATE; ALLANTOIN;
CARBOMER; XANTHAN GUM; SODIUM HYDROXIDE; CITRIC ACID; DISODIUM EDTA; TETRASODIUM EDTA;
SODIUM BENZOATE; POTASSIUM SORBATE; METHYLPARABEN; PROPYLPARABEN; CAPRYLYL GLYCOL;
1,2-HEXANEDIOL; PENTYLENE GLYCOL; SQUALANE; BUTYROSPERMUM PARKII BUTTER;
SIMMONDSIA CHINENSIS SEED OIL; ALOE BARBADENSIS LEAF JUICE; CERAMIDE NP; CERAMIDE AP;
CERAMIDE EOP; CHOLESTEROL; PHYTOSPHINGOSINE; SODIUM LAUROYL LACTYLATE; ASCORBIC ACID;
SODIUM ASCORBYL PHOSPHATE; ASCORBYL GLUCOSIDE; RETINOL; RETINYL PALMITATE; SALICYLIC ACID;
GLYCOLIC ACID; LACTIC ACID; MANDELIC ACID; AZELAIC ACID; BENZOYL PEROXIDE; ZINC OXIDE;
TITANIUM DIOXIDE; ETHYLHEXYL METHOXYCINNAMATE; BUTYL METHOXYDIBENZOYLMETHANE; OCTOCRYLENE;
HOMOSALATE; ETHYLHEXYL SALICYLATE; BIS-ETHYLHEXYLOXYPHENOL METHOXYPHENYL TRIAZINE;
SODIUM LAURETH SULFATE; SODIUM LAURYL SULFATE; COCAMIDOPROPYL BETAINE; DECYL GLUCOSIDE;
COCO-GLUCOSIDE; SODIUM CHLORIDE; POLYSORBATE 20; POLYSORBATE 80;
PEG-40 HYDROGENATED CASTOR OIL; PARFUM; LINALOOL; LIMONENE; CITRONELLOL; GERANIOL;
HEXYL CINNAMAL; BENZYL ALCOHOL; ALCOHOL DENAT.; ISODODECANE; CYCLOPENTASILOXANE;
DIMETHICONOL; ACRYLATES/C10-30 ALKYL ACRYLATE CROSSPOLYMER;
AMMONIUM ACRYLOYLDIMETHYLTAURATE/VP COPOLYMER; HYDROXYETHYLCELLULOSE; SODIUM POLYACRYLATE;
POLYACRYLATE CROSSPOLYMER-6; GLYCERYL CAPRYLATE; SORBITAN OLIVATE; CETEARYL OLIVATE;
ARGININE; ADENOSINE; MADECASSOSIDE; CENTELLA ASIATICA EXTRACT; CAMELLIA SINENSIS LEAF EXTRACT;
PALMITOYL TRIPEPTIDE-1; PALMITOYL TETRAPEPTIDE-7; ACETYL HEXAPEPTIDE-8; BAKUCHIOL; SODIUM PCA;
UREA; BETAINE; TREHALOSE; CI 77891; CI 77491; MICA; KAOLIN; TALC; SILICA
"""

# Text found on packaging that is not an ingredient. A good matcher leaves all of these
# unmatched. "FRAGRANCE FREE" matters most: matching it to FRAGRANCE would put a fragrance
# warning on a fragrance-free product.
NEGATIVES = """
INGREDIENTS; MADE IN FRANCE; MADE IN KOREA; MADE IN USA; NET WT 1.7 OZ; 50 ML; 1.7 FL OZ;
DIST. BY; DISTRIBUTED BY; MANUFACTURED FOR; KEEP OUT OF REACH OF CHILDREN;
FOR EXTERNAL USE ONLY; AVOID CONTACT WITH EYES; IF IRRITATION OCCURS DISCONTINUE USE;
STORE IN A COOL DRY PLACE; BEST BEFORE END; LOT NO; EXP 2027; BATCH CODE; MAY CONTAIN;
DERMATOLOGIST TESTED; FRAGRANCE FREE; ALCOHOL FREE; PARABEN FREE; SULFATE FREE;
NON-COMEDOGENIC; HYPOALLERGENIC; CRUELTY FREE; VEGAN; RECYCLABLE; PLEASE RECYCLE;
WWW.EXAMPLE.COM; PATENT PENDING; PAO 12M; SPF 30; BROAD SPECTRUM;
WATER RESISTANT 40 MINUTES; APPLY LIBERALLY; SHAKE WELL BEFORE USE; DIRECTIONS; WARNINGS;
ACTIVE INGREDIENTS; INACTIVE INGREDIENTS; PURPOSE; SUNSCREEN; MOISTURIZER; NIGHT CREAM;
GENTLE CLEANSER; FOR ALL SKIN TYPES; CERTIFIED ORGANIC; 100% NATURAL;
QUESTIONS? CALL 1-800-555-0100
"""

# Characters OCR commonly confuses, in upper case (names are upper-cased before matching).
CONFUSIONS = {
    "O": "0Q",
    "0": "O",
    "I": "1L",
    "L": "1I",
    "1": "IL",
    "S": "5",
    "5": "S",
    "B": "8",
    "8": "B",
    "E": "F",
    "F": "E",
    "C": "GE",
    "G": "C",
    "U": "V",
    "V": "U",
    "N": "H",
    "H": "N",
    "T": "I",
    "Z": "2",
    "A": "4",
    "D": "O",
    "R": "P",
    "P": "R",
}
MULTI = [("RN", "M"), ("M", "RN"), ("CL", "D"), ("D", "CL"), ("VV", "W"), ("W", "VV")]
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _split_list(text: str) -> list[str]:
    return [name.strip() for name in text.replace("\n", " ").split(";") if name.strip()]


def corrupt(name: str, errors: int, rng: random.Random) -> str:
    """Apply `errors` random OCR-style mistakes."""
    text = name
    for _ in range(errors):
        operation = rng.choice(["confuse", "confuse", "multi", "delete", "insert", "space"])
        position = rng.randrange(len(text))
        if operation == "confuse" and text[position] in CONFUSIONS:
            text = text[:position] + rng.choice(CONFUSIONS[text[position]]) + text[position + 1 :]
        elif operation == "multi":
            options = [(a, b) for a, b in MULTI if a in text]
            if options:
                a, b = rng.choice(options)
                text = text.replace(a, b, 1)
            else:
                text = text[:position] + text[position + 1 :]
        elif operation == "insert":
            text = text[:position] + rng.choice(LETTERS) + text[position:]
        elif operation == "space":
            if " " in text and rng.random() < 0.5:
                text = text.replace(" ", "", 1)  # two words run together
            else:
                text = text[:position] + " " + text[position:]
        elif len(text) > 1:  # delete, or a confusion with no candidate letter
            text = text[:position] + text[position + 1 :]
    return text


@dataclass
class Query:
    text: str
    expected: str | None  # INCI name, or None for a negative


def synthetic(names: list[str], rng: random.Random) -> list[Query]:
    return [Query(corrupt(n, errors, rng), n) for n in names for errors in (1, 2, 3)]


def ocr_queries(names: list[str]) -> list[Query]:
    """Draw each name as a label line at three quality levels, and read it back with OCR."""
    import io

    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    from app.ocr.image import prepare_image
    from app.ocr.tesseract import extract_text

    def render(name: str, size: int, blur: float, scale: float, quality: int) -> bytes:
        font = ImageFont.load_default(size=size)
        width = int(font.getlength(name)) + 2 * size
        image = Image.new("L", (width, size * 3), 255)
        ImageDraw.Draw(image).text((size, size), name.title(), fill=0, font=font)
        if scale != 1:
            image = image.resize((int(image.width * scale), int(image.height * scale)))
        image = image.filter(ImageFilter.GaussianBlur(blur))
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=quality)
        return buffer.getvalue()

    # (font size, blur radius, scale, JPEG quality). Tuned so Tesseract makes real mistakes
    # ("Partum", "Ethythexyt Methoxycinnamate") rather than reading everything or nothing.
    levels = {"mild": (20, 1.0, 1, 40), "blurred": (18, 1.2, 1, 30), "small": (14, 0.8, 1, 30)}
    queries, empty = [], 0
    for level, settings in levels.items():
        for name in names:
            text = " ".join(extract_text(prepare_image(render(name, *settings))).split())
            if text:
                queries.append(Query(text, name))
            else:
                empty += 1  # nothing to match; the scan endpoint answers 422 for these
        print(f"  OCR level '{level}' done", file=sys.stderr)
    print(
        f"  OCR read nothing for {empty} of {len(levels) * len(names)} images; those are left out",
        file=sys.stderr,
    )
    return queries


class NeuralMatcher(IngredientMatcher):
    """The same matcher, except that candidates are retrieved by sentence embeddings."""

    MODEL = "sentence-transformers/all-MiniLM-L6-v2"

    def __init__(self, ingredients, fuzzy_threshold):
        from sentence_transformers import SentenceTransformer

        super().__init__(ingredients, fuzzy_threshold)
        self._model = SentenceTransformer(self.MODEL, device="cpu")
        started = time.perf_counter()
        self._embeddings = self._model.encode(
            self._names, batch_size=256, normalize_embeddings=True, show_progress_bar=False
        )
        print(
            f"  embedded {len(self._names)} names in {time.perf_counter() - started:.0f} s",
            file=sys.stderr,
        )

    def _retrieve(self, queries):
        vectors = self._model.encode(queries, normalize_embeddings=True, show_progress_bar=False)
        top = []
        for start in range(0, len(vectors), 256):
            similarities = vectors[start : start + 256] @ self._embeddings.T
            best = np.argpartition(-similarities, CANDIDATES_PER_ENTRY - 1, axis=1)
            for row, indexes in zip(similarities, best[:, :CANDIDATES_PER_ENTRY], strict=True):
                top.append(sorted(indexes.tolist(), key=lambda i, row=row: -row[i]))
        return top


def retrieval_recall(matcher: IngredientMatcher, queries: list[Query]) -> tuple[float, float]:
    """How often the right ingredient is the single most vector-similar name, and how often
    it is among the candidates passed to the edit-distance stage."""
    retrieved = matcher._retrieve([normalize_name(q.text) or "?" for q in queries])
    owners = [[matcher._owners[i].inci_name for i in indexes] for indexes in retrieved]
    first = sum(o[0] == q.expected for o, q in zip(owners, queries, strict=True))
    anywhere = sum(q.expected in o for o, q in zip(owners, queries, strict=True))
    return first / len(queries), anywhere / len(queries)


def evaluate(matcher: IngredientMatcher, queries: list[Query]) -> tuple[list[tuple], float]:
    """(expected, matched INCI name or None, score) per query, and ms per 30-entry label."""
    started = time.perf_counter()
    matches = matcher.match_many([q.text for q in queries])
    per_label_ms = (time.perf_counter() - started) * 1000 / len(queries) * 30
    return [
        (q.expected, m.inci_name if m else None, m.score if m else 0.0)
        for q, m in zip(queries, matches, strict=True)
    ], per_label_ms


def table(results: dict[str, list[tuple]]) -> str:
    lines = ["| threshold | " + " | ".join(results) + " |", "|---|" + "---|" * len(results)]
    for threshold in THRESHOLDS:
        cells = []
        for rows in results.values():
            accepted = [(e, m) for e, m, s in rows if m is not None and s >= threshold]
            if rows[0][0] is None:  # negatives: share wrongly matched
                cells.append(f"{len(accepted) / len(rows):.0%} matched")
                continue
            right = sum(1 for e, m in accepted if e == m)
            wrong = len(accepted) - right
            cells.append(f"{right / len(rows):.1%} right, {wrong / len(rows):.1%} wrong")
        lines.append(f"| {threshold:.2f} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--neural", action="store_true", help="also measure MiniLM embeddings")
    parser.add_argument("--no-ocr", action="store_true", help="skip the Tesseract set")
    args = parser.parse_args()

    inventory, _ = read_inventory()
    planned = plan_ingredients(inventory, read_annex_iii(), get_rules(), LoadReport())
    ingredients = [
        # Sorted: set order changes between runs (string hashing is randomized per process),
        # and the order decides which of two equally close names wins a tie.
        IndexedIngredient(uuid.uuid5(uuid.NAMESPACE_OID, name), name, tuple(sorted(plan.aliases)))
        for name, plan in planned.items()
    ]
    common = _split_list(COMMON)
    missing = [n for n in common if n not in planned]
    assert not missing, f"not in CosIng: {missing}"

    rng = random.Random(SEED)
    sets = {
        "common-synthetic": synthetic(common, rng),
        "random-synthetic": synthetic(rng.sample(sorted(planned), 1000), rng),
        "negatives": [Query(text, None) for text in _split_list(NEGATIVES)],
    }
    if not args.no_ocr:
        sets["common-ocr"] = ocr_queries(common)
        unchanged = sum(q.text.upper() == q.expected for q in sets["common-ocr"])
        print(
            f"  OCR returned the exact name for {unchanged} of {len(sets['common-ocr'])}",
            file=sys.stderr,
        )

    methods = {"character n-gram vectors": IngredientMatcher}
    if args.neural:
        methods["MiniLM sentence embeddings"] = NeuralMatcher
    positive_sets = [name for name in sets if name != "negatives"]
    for label, cls in methods.items():
        started = time.perf_counter()
        matcher = cls(ingredients, fuzzy_threshold=0.01)  # keep every best guess, filter below
        build_s = time.perf_counter() - started
        results, timings = {}, {}
        for name, queries in sets.items():
            results[name], timings[name] = evaluate(matcher, queries)
        print(f"\n### Retrieval by {label}\n")
        print(
            f"Index: {len(matcher)} ingredients and their aliases, built in {build_s:.1f} s. "
            f"Ambiguous aliases dropped: {matcher.ambiguous_alias_count}. "
            "Matching time per 30-entry label: "
            + ", ".join(f"{n} {t:.0f} ms" for n, t in timings.items())
            + ".\n"
        )
        print(f"| set | right name ranked first | right name in top {CANDIDATES_PER_ENTRY} |")
        print("|---|---|---|")
        for name in positive_sets:
            first, anywhere = retrieval_recall(matcher, sets[name])
            print(f"| {name} | {first:.1%} | {anywhere:.1%} |")
        print("\nAfter the edit-distance decision, by threshold:\n")
        print(table(results))
        negatives = sorted(
            (
                (q.text, m, s)
                for q, (_, m, s) in zip(sets["negatives"], results["negatives"], strict=True)
                if m is not None
            ),
            key=lambda row: -row[2],
        )
        print(
            "\nHighest-scoring negatives: "
            + "; ".join(f"{text} -> {m} ({s:.2f})" for text, m, s in negatives[:8])
        )
        threshold = get_settings().fuzzy_match_threshold
        for name in ("common-synthetic", "common-ocr"):
            if name not in sets:
                continue
            wrong = [
                f"{q.text} -> {m} (expected {e}, {s:.2f})"
                for q, (e, m, s) in zip(sets[name], results[name], strict=True)
                if m is not None and m != e and s >= threshold
            ]
            print(
                f"\nWrong matches in {name} at the configured threshold {threshold}: "
                + ("; ".join(wrong) or "none")
            )


if __name__ == "__main__":
    main()
