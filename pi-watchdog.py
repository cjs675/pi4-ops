#!/usr/bin/env python3
"""Raspberry Pi 4 Thermal & Throttling Watchdog Daemon.

Monitors CPU temperature and voltage throttling flags via vcgencmd,
logging warnings or triggering alerts if thresholds are breached.
"""

from __future__ import annotations

import logging
import subprocess
import time

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("pi-watchdog")

CHECK_INTERVAL_S = 60
TEMP_WARNING_C = 75.0
TEMP_CRITICAL_C = 82.0


def get_cpu_temp() -> float | None:
    try:
        res = subprocess.run(
            ["vcgencmd", "measure_temp"], capture_output=True, text=True, check=True
        )
        # Output format: temp=45.0'C
        line = res.stdout.strip()
        if "=" in line and "'" in line:
            val_str = line.split("=")[1].split("'")[0]
            return float(val_str)
    except Exception:
        pass
    return None


def get_throttled_status() -> str | None:
    try:
        res = subprocess.run(
            ["vcgencmd", "get_throttled"], capture_output=True, text=True, check=True
        )
        return res.stdout.strip()
    except Exception:
        return None


def run_watchdog() -> None:
    logger.info("Starting Pi 4 thermal & throttling watchdog...")
    while True:
        temp = get_cpu_temp()
        throttled = get_throttled_status()

        if temp is not None:
            if temp >= TEMP_CRITICAL_C:
                logger.critical("CRITICAL CPU TEMP: %.1f°C! Risk of thermal shutdown.", temp)
            elif temp >= TEMP_WARNING_C:
                logger.warning("High CPU temperature detected: %.1f°C", temp)
            else:
                logger.info("CPU Temp: %.1f°C", temp)

        if throttled:
            logger.info("Throttled status: %s", throttled)

        time.sleep(CHECK_INTERVAL_S)


if __name__ == "__main__":
    run_watchdog()
