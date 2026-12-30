#!/usr/bin/env bash
# Runs on the server, sent by deploy.sh (DECISION_LOG.md D-073): compressed swap in memory
# (zram), so the 1 GB Micro has room to build the app's image and to read a large photo.
#
# Not a swap file on disk: memory paged out there could hold a visitor's photo or text after
# the request, and the demo promises nothing is stored. zram never writes to disk.
# Skipped on a server with 4 GB or more. Safe to rerun; it stays on across reboots.
set -euo pipefail

memory_mb=$(awk '/^MemTotal:/ {print int($2 / 1024)}' /proc/meminfo)
if ((memory_mb >= 4096)); then
  echo "No swap needed: $memory_mb MB of memory"
  exit 0
fi

if grep -q '^/dev/zram' <<<"$(swapon --show=NAME --noheadings)"; then
  echo "zram swap is already on:"
  swapon --show
  exit 0
fi

# Oracle's Ubuntu kernel may keep the zram module in the extra modules package.
if ! sudo modprobe zram 2>/dev/null; then
  sudo apt-get install -y "linux-modules-extra-$(uname -r)"
  sudo modprobe zram
fi

sudo apt-get install -y systemd-zram-generator
# Up to the size of the memory itself, compressed with zstd, so it uses less than it holds.
sudo tee /etc/systemd/zram-generator.conf >/dev/null <<'EOF'
[zram0]
zram-size = ram
compression-algorithm = zstd
EOF
sudo systemctl daemon-reload
sudo systemctl start systemd-zram-setup@zram0.service
swapon --show
