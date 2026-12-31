#!/usr/bin/env bash
# Kernel memory and dirty page tuning for Raspberry Pi 4 (SSD + zram)

set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "[-] Must be run as root (sudo)."
    exit 1
fi

echo "[+] Applying Pi 4 memory and I/O kernel tuning..."

cat << 'EOF' > /etc/sysctl.d/99-pi4-ops.conf
# Aggressive zram swappiness
vm.swappiness = 100

# Smooth out disk write bursts (prevent I/O freezes on SD/SSD)
vm.dirty_background_ratio = 5
vm.dirty_ratio = 10

# Increase max memory map areas for DuckDB/Python analytics
vm.max_map_count = 262144
EOF

sysctl --system
echo "[+] Kernel parameters applied successfully!"
