#!/usr/bin/env bash
# Adds the label photo that flow 02 picks to the simulator's photo library.
#
# The photo is an Open Beauty Facts ingredient photo (CC BY-SA) from the Phase 6 evaluation
# set. Photos aren't committed, so if the evaluation set isn't on this machine, this one photo
# is downloaded from the URL recorded in its label file.
#
# Usage: mobile/e2e/add-test-photo.sh            (the booted simulator)
#        DEVICE=<udid> mobile/e2e/add-test-photo.sh
set -euo pipefail
cd "$(dirname "$0")/../.."

LABEL=ml/data/real/labels/obf-0768614138129.json
PHOTO=ml/data/real/photos/obf-0768614138129.jpg

if [ ! -f "$PHOTO" ]; then
  URL=$(python3 -c "import json, sys; print(json.load(open(sys.argv[1]))['photo_url'])" "$LABEL")
  mkdir -p "$(dirname "$PHOTO")"
  curl -fsSL -o "$PHOTO" "$URL"
fi

xcrun simctl addmedia "${DEVICE:-booted}" "$PHOTO"
echo "Added $PHOTO. Flow 02 picks the newest photo in the library, so add it last."
