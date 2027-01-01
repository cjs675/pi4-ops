# pi4-ops

Raspberry Pi 4 operations, hosting configurations, hardware optimizations, and system daemons.
Designed for self-hosted edge servers (e.g. running `lighter` / `lit motion` via SQLite + DuckDB).

## Contents
- `BASELINE.md`: Before-state analysis and goals for the Pi 4 host optimizations.
- `zram-setup.sh`: Compressed in-memory swap configuration.
- `tune-sysctl.sh`: Kernel memory / dirty-page tuning (`/etc/sysctl.d/99-pi4-ops.conf`).
- `tmpfs-wal.md`: Staging transient SQLite WAL/shm and DuckDB temp space in RAM.
- `pi-watchdog.py`: Thermal and voltage throttling monitoring daemon.

Application units (`drain-lit.service`, etc.) live in the host's
`/etc/systemd/system`, not in this repo.
