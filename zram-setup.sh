#!/usr/bin/env bash
# zram setup script for Raspberry Pi 4
# Configures compressed in-memory swap to protect storage and prevent OOM kills.

set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "[-] Must be run as root (sudo)."
    exit 1
fi

echo "[+] Resetting existing zram device..."
swapoff /dev/zram0 2>/dev/null || true
if [[ -f /sys/block/zram0/reset ]]; then
    echo 1 > /sys/block/zram0/reset 2>/dev/null || true
fi
modprobe -r zram 2>/dev/null || true

echo "[+] Loading zram module..."
modprobe zram num_devices=1

# Wait briefly for zram0 to appear
while [[ ! -b /dev/zram0 ]]; do
    sleep 0.1
done

echo "[+] Configuring zram algorithm (zstd/lz4)..."
if ! echo "zstd" > /sys/block/zram0/comp_algorithm 2>/dev/null; then
    echo "lz4" > /sys/block/zram0/comp_algorithm || true
fi

echo "[+] Setting zram disk size (2GB)..."
echo "2G" > /sys/block/zram0/disksize

echo "[+] Setting up swap area..."
mkswap /dev/zram0
swapon -p 100 /dev/zram0

echo "[+] zram swap active successfully!"
swapon --summary
