# Task 2: SQLite WAL & DuckDB Temp Staging on `tmpfs`

**Status (2027-01-01): partly implemented, and the DuckDB half is not wanted.**

- The mount below **is** in place — `tmpfs /mnt/ramdisk ... size=512M,noatime` is
  in `/etc/fstab` and mounted.
- **Nothing uses it.** It sits at 0% used.
- Do **not** stage SQLite WAL/SHM there: SQLite requires the WAL to live on the
  same filesystem as its database, so it cannot be symlinked off to tmpfs. The
  app already sets `PRAGMA temp_store=MEMORY`, which keeps SQLite temp objects
  in RAM.
- `DUCKDB_TEMP_DIRECTORY` was never wired up, and measurement says it is not
  needed. DuckDB's `temp_directory` resolves to a relative `.tmp` under the
  service working directory and that path has never existed — it has never
  spilled. Its `memory_limit` is ~6.1 GiB against a 258 MB working set. Pointing
  spill at a *smaller* tmpfs would only add memory pressure.

To eliminate write amplification and protect your SD card/SSD during continuous high-frequency WebSocket trade ingestion:

## 1. Mount `/tmp` or a dedicated directory on `tmpfs`
In `/etc/fstab`, add:
```text
tmpfs /mnt/ramdisk tmpfs defaults,size=512M,noatime 0 0
```

## 2. Symlink SQLite WAL/SHM or run ingestion workspace in RAM
For transient DB operations or temporary DuckDB sort spill spaces:
```bash
export DUCKDB_TEMP_DIRECTORY="/mnt/ramdisk/duckdb_temp"
mkdir -p "$DUCKDB_TEMP_DIRECTORY"
```
*(Note: Keep primary persistent databases on the persistent SSD, but stage transient WAL / shm / sort buffers in RAM where safe.)*
