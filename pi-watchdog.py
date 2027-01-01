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

# vcgencmd get_throttled returns a bitmask. The low bits are live conditions;
# bits 16-19 latch "has occurred" flags that survive until the next reboot.
CURRENT_FLAGS = [
    (0, "under-voltage detected"),
    (1, "arm frequency capped"),
    (2, "currently throttled"),
    (3, "soft temperature limit active"),
]
LATCHED_FLAGS = [
    (16, "under-voltage has occurred"),
    (17, "arm frequency capping has occurred"),
    (18, "throttling has occurred"),
    (19, "soft temperature limit has occurred"),
]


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


def parse_throttled(raw: str | None) -> int | None:
    """Turn `throttled=0x80000` into an int, or None when unavailable."""
    if not raw:
        return None
    _, _, value = raw.partition("=")
    try:
        return int(value.strip(), 16)
    except ValueError:
        return None


def describe_throttle(value: int) -> tuple[list[str], list[str]]:
    """Split a throttle bitmask into (active now, latched since boot) reasons."""
    active = [text for bit, text in CURRENT_FLAGS if value & (1 << bit)]
    latched = [text for bit, text in LATCHED_FLAGS if value & (1 << bit)]
    return active, latched


def run_watchdog() -> None:
    logger.info("Starting Pi 4 thermal & throttling watchdog...")
    last_throttled: int | None = None
    while True:
        temp = get_cpu_temp()
        throttled = parse_throttled(get_throttled_status())

        if temp is not None:
            if temp >= TEMP_CRITICAL_C:
                logger.critical("CRITICAL CPU TEMP: %.1f°C! Risk of thermal shutdown.", temp)
            elif temp >= TEMP_WARNING_C:
                logger.warning("High CPU temperature detected: %.1f°C", temp)
            else:
                logger.info("CPU Temp: %.1f°C", temp)

        # Latched bits stay set until reboot, so only report on change.
        if throttled is not None and throttled != last_throttled:
            active, latched = describe_throttle(throttled)
            if active:
                logger.critical(
                    "Throttling ACTIVE (0x%05x): %s", throttled, ", ".join(active)
                )
            if latched:
                logger.warning(
                    "Throttled at some point since boot (0x%05x): %s",
                    throttled,
                    ", ".join(latched),
                )
            if not active and not latched:
                logger.info("Throttle flags clear (0x%05x)", throttled)
            last_throttled = throttled

        time.sleep(CHECK_INTERVAL_S)


if __name__ == "__main__":
    run_watchdog()
