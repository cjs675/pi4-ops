# Task 2: SQLite WAL & DuckDB Temp Staging on `tmpfs`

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
