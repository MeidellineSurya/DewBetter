# The demo's sample photo

`static/sample-label.jpg` is what the page's "Check the sample label" button checks (D-071).

**Source:** Open Beauty Facts, product 1636088559001999:
<https://world.openbeautyfacts.org/product/1636088559001999>. The photo is
<https://images.openbeautyfacts.org/images/products/163/608/855/9001999/ingredients_en.5.full.jpg>,
one of the 60 real photos in the cleanup model's evaluation (`ml/data/real/`).

**Licence:** Open Beauty Facts product photos are under Creative Commons Attribution-ShareAlike
(CC BY-SA), as its data page says: <https://world.openbeautyfacts.org/data>. The page names no
version. This edited copy is shared under the same licence.

**Changed:** an importer's address sticker in the bottom-right corner, which showed part of a
name, is covered with a plain box in the label's own colour (x 1830 onward, y 900 onward, at
the photo's full 2603 × 1347). Nothing else was changed: same size, re-saved as JPEG at
quality 90, with no metadata. The page says the sticker is covered wherever it offers or shows
the photo.

**The small copy:** `static/sample-label-small.jpg` is the same edited photo scaled to 360 × 186
with Pillow (JPEG quality 82, no metadata, 26 KB), shown on the page's Sample label tab so the
page doesn't load the full photo before anyone asks for it. Same source, credit and licence.

**Why this one:** of the 60 photos, run through the demo's own check in its container, it was
the one the model read in full that shows a flag even with no skin profile (sun sensitivity,
from lactic acid), and three with "sensitive" ticked. Checked after the edit, three runs each:
26 of 26 names recognised, read by the model, with those same flags.
