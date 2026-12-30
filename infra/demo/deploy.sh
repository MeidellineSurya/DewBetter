#!/usr/bin/env bash
# From the Mac: puts the public demo on a fresh Ubuntu server, or updates it (D-071).
#
#   infra/demo/deploy.sh ubuntu@<server address> [git branch, tag or commit; default main]
#
# 1. installs Docker on the server (install_docker.sh), and on a small server turns on swap in
#    memory (zram_swap.sh), once
# 2. clones the public repo there, or moves it to the given commit
# 3. copies the cleanup model (500 MB; rsync skips it when unchanged), only if the server's
#    .env turns the model on (D-073)
# 4. runs infra/demo/up.sh there, which builds, sets up and starts everything
# It stops before step 4 if the server has no infra/demo/.env yet: make-env.sh writes it, and
# you run that yourself, so no secret passes through this script.
set -euo pipefail

host=${1:?usage: infra/demo/deploy.sh ubuntu@<server address> [git ref]}
ref=${2:-main}
here="$(cd "$(dirname "$0")" && pwd)"
models="$here/../../ml/outputs/gguf"
repo=https://github.com/MeidellineSurya/DewBetter.git
# The demo server's own key (DEMO_SSH_KEY to use another). accept-new trusts the server's
# host key the first time, then refuses if it ever changes.
key=${DEMO_SSH_KEY:-$HOME/.ssh/dewbetter_demo}
ssh_options=(-i "$key" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new)
# shellcheck disable=SC2029  # the command is meant to be built here, on the Mac
remote() { ssh "${ssh_options[@]}" "$host" "$@"; }

echo "1/4 Docker on the server, and swap in memory if it's small"
remote 'bash -s' <"$here/install_docker.sh"
remote 'bash -s' <"$here/zram_swap.sh"

echo "2/4 The code, at $ref"
remote "
  set -e
  [ -d DewBetter ] || git clone --quiet $repo DewBetter
  git -C DewBetter fetch --quiet --tags origin '$ref'
  git -C DewBetter checkout --quiet --detach FETCH_HEAD
  git -C DewBetter log --oneline -1
"

echo "3/4 The cleanup model, if this server runs it"
if remote grep -qs compose.model.yaml DewBetter/infra/demo/.env; then
  remote mkdir -p DewBetter/infra/demo/model
  rsync --archive --compress --progress --rsh "ssh ${ssh_options[*]}" \
    "$models/dewbetter-cleanup-q8_0.gguf" "$models/Modelfile.q8_0" \
    "$host:DewBetter/infra/demo/model/"
else
  echo "Not copied: this server runs without the model."
fi

echo "4/4 Building and starting it"
if ! remote test -e DewBetter/infra/demo/.env; then
  echo "The server has no infra/demo/.env yet. Make it yourself, then run this again:"
  echo "  ssh -i $key $host"
  echo "  DewBetter/infra/demo/make-env.sh"
  exit 2
fi
remote DewBetter/infra/demo/up.sh
