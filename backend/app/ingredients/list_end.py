"""Where a label's ingredient list ends, for the splitter on a server without the model
(DECISION_LOG.md D-074).

The splitter (splitter.py) joins every line after "Ingredients:" and cuts at commas, so
whatever is printed after the list, such as footnotes, a slogan or an address, ends up glued
to the list's last name, and that name is lost. The cleanup model knows where a list ends; the
public demo's 1 GB server can't run it (D-073). These two rules run in front of the splitter
there instead:

1. Text after the list is dropped. Tesseract writes a blank line between blocks of text. The
   list runs up to the last block that reads like a list (two or more commas or semicolons, or
   its own "Ingredients:" heading), and on through any block that follows a trailing comma.
   Tesseract often breaks one list into several blocks, even mid-name, so a block with no
   commas inside the list is kept: only the blocks after the list's end go.
2. Then a full stop between two names separates them, as in "Ethyl Acetate. Citral". Not after
   a short abbreviation, so "Vit. E" and "C.I. 77891" stay whole.

The splitter itself is unchanged, so its measured scores (ml/results/README.md) still hold.
"""

import re

from app.ingredients.splitter import _HEADING as HEADING  # the splitter's, so they agree

# A full stop after a word of four or more letters, or after a closing bracket or quote, then a
# capital: the end of one name and the start of the next.
_FULL_STOP_BETWEEN_NAMES = re.compile(r"(?:(?<=[A-Za-z]{4})|(?<=[)\]’”']))\.\s+(?=[A-Z])")
_BLANK_LINE = re.compile(r"\n\s*\n")
_ENDS_WITH_SEPARATOR = re.compile(r"[,;]\s*$")


def tidy_for_splitter(text: str) -> str:
    """The OCR text with the text after the list dropped, then full stops between names made
    commas. Text with no block that reads like a list comes back as it was.

    In that order: made commas first, the full stops in a footer ("Made in Germany.
    Distributed by ...") would make it read like a list, and a list's closing full stop would
    join it to the block after it."""
    return _FULL_STOP_BETWEEN_NAMES.sub(", ", _drop_text_after_list(text))


def _reads_like_a_list(block: str) -> bool:
    return len(re.findall(r"[,;]", block)) >= 2 or HEADING.search(block) is not None


def _drop_text_after_list(text: str) -> str:
    blocks = _BLANK_LINE.split(text)
    list_blocks = [index for index, block in enumerate(blocks) if _reads_like_a_list(block)]
    if not list_blocks:
        return text
    kept = blocks[: list_blocks[-1] + 1]
    for block in blocks[list_blocks[-1] + 1 :]:
        if not _ENDS_WITH_SEPARATOR.search(kept[-1]):
            break
        kept.append(block)
    return "\n\n".join(kept)
