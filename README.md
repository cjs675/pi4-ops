# pi4-ops

Raspberry Pi 4 operations, hosting configurations, hardware optimizations, and system daemons.
Designed for self-hosted edge servers (e.g. running `lighter` / `lit motion` via SQLite + DuckDB).

## Contents
- `zram-setup.sh`: Compressed in-memory swap configuration.
- `tmpfs-wal.md`: Staging transient SQLite WAL/shm and DuckDB temp space in RAM.
- `lighter.service`: Hardened systemd unit file with resource limits (`CPUQuota`, `MemoryMax`).
- `pi-watchdog.py`: Thermal and voltage throttling monitoring daemon.
