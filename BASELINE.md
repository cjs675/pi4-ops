# Baseline: Raspberry Pi 4 Host Optimizations (`exp/pi-optimizations`)

## 1. Scope
Tasks #1-4 target hardware efficiency, storage endurance, and runtime reliability on the Raspberry Pi 4 live production host running `lit.drainsystems.dev` (FastAPI + SQLite + DuckDB).

## 2. Before State Analysis
- **Swap / Memory**: Default ZFS/swap on SD card or SSD risks write wear and latency spikes under concurrent DuckDB vector queries.
- **I/O Write Amplification**: Continuous WebSocket trade ingestion writes heavily to SQLite WAL (`.db-wal`) files, creating high IOPS on storage.
- **Service Resilience**: Unbounded systemd execution risks CPU/RAM saturation during peak market volatility or background cron syncs.
- **Thermal Health**: Sustained 24/7 ingestion runs without automated thermal/throttling checks risk silent clock-down (throttling).

## 3. Goals
Provide automated setup scripts and hardened configurations for:
1. `zram` compressed in-memory swap.
2. `tmpfs` staging for SQLite WAL/temp files.
3. Hardened systemd service guardrails (`CPUQuota`, `MemoryMax`).
4. Thermal & voltage throttling watchdog daemon.
