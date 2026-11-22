# ml/data: sources and licences

| Folder | Contents | In git? |
|---|---|---|
| `raw/` | The Open Beauty Facts CSV export, as downloaded | No, about 20 MB; download it (see `../README.md`) |
| `generated/` | Training, validation and test examples written by `prepare_data.py` | No, regenerable in about 6 minutes |
| `real/photos/` | Label photos for the evaluation set | No, see below |
| `real/labels/` | One file per photo: its OCR text, a draft list, and the hand-checked list | Yes |

## Open Beauty Facts: the ingredient lists

**Source:** Open Beauty Facts, <https://world.openbeautyfacts.org>, CSV export `en.openbeautyfacts.org.products.csv.gz`, downloaded 2026-11-21.

**Licence:** the database is under the Open Database License (ODbL) 1.0, and its individual contents are under the Database Contents License (DbCL). Product photos are under Creative Commons Attribution-ShareAlike (CC BY-SA). The Open Beauty Facts data page names no version for the photo licence.

> Contains data from Open Beauty Facts, available under the Open Database License.

**Share-alike:** under the ODbL, a database adapted from this one must be shared under the same licence. The generated training data and the label files are such adaptations, so they are ODbL too. Open Beauty Facts' pages don't say how share-alike applies to a model trained on the data. This project gives the attribution above wherever the model is described.

**Changes made:** lists were filtered to those whose every entry is an exact CosIng name, deduplicated, and turned into noisy OCR text by `prepare_data.py`. In the label files, the draft lists are corrected by hand against the photos.

Open Beauty Facts' terms note that the data can contain errors and must not be used for medical purposes. DewBetter's flags are information, not medical advice, and are checked against the cited rules in `backend/app/ingredients/rules.toml`, not against this data.

## Label photos

The Open Beauty Facts photos (CC BY-SA) are downloaded by `real_photos.py fetch` and kept out of git. They may show trademarked packaging, and the evaluation needs only their OCR text, which the label files keep. Each label file records the photo's URL, its product page and its licence. Photos you add yourself with `real_photos.py add` stay local too.
