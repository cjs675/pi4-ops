#!/usr/bin/env python3
"""Automated SQLite and DuckDB maintenance script for Lit Motion / Lighter.

Runs WAL checkpoints, incremental vacuums, and query planner analysis
on all SQLite databases in the data directory during quiet windows.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("db-maintenance")

DATA_DIR = Path("/home/pi/lighter/data")


def maintain_sqlite_db(db_path: Path) -> None:
    logger.info("Maintaining SQLite DB: %s", db_path.name)
    try:
        conn = sqlite3.connect(db_path)
        # Checkpoint WAL
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        # Optimize query planner stats
        conn.execute("ANALYZE;")
        # Reclaim unused space
        conn.execute("PRAGMA incremental_vacuum;")
        conn.close()
        logger.info("Successfully maintained %s", db_path.name)
    except Exception as e:
        logger.error("Failed to maintain %s: %s", db_path.name, e)


def main() -> None:
    if not DATA_DIR.exists():
        logger.warning("Data directory not found at %s", DATA_DIR)
        return

    logger.info("Starting database maintenance sweep across %s", DATA_DIR)
    db_files = list(DATA_DIR.glob("**/*.db")) + list(DATA_DIR.glob("**/*.sqlite"))
    for db in db_files:
        if "-wal" in db.name or "-shm" in db.name:
            continue
        maintain_sqlite_db(db)
    logger.info("Database maintenance complete.")


if __name__ == "__main__":
    main()
