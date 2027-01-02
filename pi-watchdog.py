#!/usr/bin/env python3
"""Raspberry Pi 4 thermal guardian.

Monitors CPU temperature and throttling flags, and — beyond a plain monitor —
enforces graduated fail-safes so that a runaway workload or a hot environment
cannot cook the SoC. Each level requires the condition to persist ``SUSTAIN``
consecutive samples:

    WARN     >= warn_c       log
    SHED     >= shed_c       stop the heavy application units, keeping ssh,
                             tailscale and alerting up so the box stays reachable
    SHUTDOWN >= shutdown_c   graceful poweroff
    PANIC    >= panic_c      immediate poweroff, with no sustained requirement

Temperature is read straight from the kernel thermal zone, so the safety path
has almost no dependencies. A failed read is logged and ignored — it never
triggers an action.

Tuning is via environment variables; see ``load_config``.
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger("pi-watchdog")

THERMAL_ZONE = Path("/sys/class/thermal/thermal_zone0/temp")

# How far the temperature must fall below a threshold before that level re-arms.
HYSTERESIS_C = 5.0

# Units stopped at the SHED level. Deliberately excludes tailscale, cloudflared,
# pihole-FTL and uptime-kuma so the host stays reachable and still alerts.
DEFAULT_SHED_UNITS = ("drain-lit", "drain-ink", "drain-eyes", "drain-dir", "gpu-market")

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


@dataclass(frozen=True)
class Config:
    interval_s: int
    warn_c: float
    shed_c: float
    shutdown_c: float
    panic_c: float
    sustain: int
    shed_units: tuple[str, ...]
    shutdown_action: str
    enforce: bool
    kuma_push_url: str


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ[name])
    except (KeyError, ValueError):
        return default


def load_config() -> Config:
    shed = os.environ.get("PI_WATCHDOG_SHED_UNITS") or " ".join(DEFAULT_SHED_UNITS)
    return Config(
        interval_s=_env_int("PI_WATCHDOG_INTERVAL_S", 10),
        warn_c=_env_float("PI_WATCHDOG_WARN_C", 75.0),
        shed_c=_env_float("PI_WATCHDOG_SHED_C", 82.0),
        shutdown_c=_env_float("PI_WATCHDOG_SHUTDOWN_C", 88.0),
        panic_c=_env_float("PI_WATCHDOG_PANIC_C", 92.0),
        sustain=_env_int("PI_WATCHDOG_SUSTAIN", 6),
        shed_units=tuple(shed.split()),
        shutdown_action=os.environ.get("PI_WATCHDOG_SHUTDOWN_ACTION", "poweroff"),
        enforce=os.environ.get("PI_WATCHDOG_ENFORCE", "1").lower()
        not in {"0", "false", "no"},
        kuma_push_url=os.environ.get("PI_WATCHDOG_KUMA_PUSH_URL", "").strip(),
    )


def read_temp() -> float | None:
    """CPU temperature in Celsius, or None if the thermal zone is unreadable."""
    try:
        return int(THERMAL_ZONE.read_text().strip()) / 1000.0
    except (OSError, ValueError):
        logger.warning("Could not read %s", THERMAL_ZONE)
        return None


def get_throttled_status() -> str | None:
    try:
        res = subprocess.run(
            ["vcgencmd", "get_throttled"], capture_output=True, text=True, check=True
        )
        return res.stdout.strip()
    except (OSError, subprocess.SubprocessError):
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


def evaluate(
    temp: float,
    above: dict[str, int],
    shed_done: bool,
    shutdown_done: bool,
    cfg: Config,
) -> str | None:
    """Update the sustained-sample counters and pick an action.

    Returns ``None``, ``"warn"``, ``"shed"``, ``"shutdown"`` or ``"panic"``.
    Escalation is latched by the caller via ``shed_done`` / ``shutdown_done``.
    """
    for level, threshold in (
        ("warn", cfg.warn_c),
        ("shed", cfg.shed_c),
        ("shutdown", cfg.shutdown_c),
    ):
        above[level] = above.get(level, 0) + 1 if temp >= threshold else 0

    if temp >= cfg.panic_c:
        return "panic"
    if above["shutdown"] >= cfg.sustain and not shutdown_done:
        return "shutdown"
    if above["shed"] >= cfg.sustain and not shed_done:
        return "shed"
    if above["warn"] == cfg.sustain:
        return "warn"
    return None


def run_cmd(cmd: list[str]) -> None:
    logger.info("Running: %s", " ".join(cmd))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except OSError as exc:
        logger.error("Command error: %s", exc)
        return
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        logger.error("Command failed (%d): %s", proc.returncode, detail)


def sd_notify(state: str) -> None:
    """Tell systemd we are alive, so its WatchdogSec can catch a hung guardian."""
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(addr)
            sock.sendall(state.encode())
    except OSError:
        pass


def _kuma_ping(cfg: Config, status: str, msg: str) -> None:
    """Best-effort Uptime Kuma push alert; never blocks or breaks the guardian."""
    if not cfg.kuma_push_url:
        return
    sep = "&" if "?" in cfg.kuma_push_url else "?"
    url = (
        cfg.kuma_push_url + sep + urllib.parse.urlencode({"status": status, "msg": msg})
    )
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            logger.info("Kuma push (%s) -> HTTP %s", status, resp.status)
    except (OSError, urllib.error.URLError) as exc:
        logger.warning("Kuma push failed: %s", exc)


def act(
    action: str, temp: float, cfg: Config, shed_done: bool, shutdown_done: bool
) -> tuple[bool, bool]:
    """Execute an action, returning the updated (shed_done, shutdown_done)."""
    if action == "panic":
        logger.critical(
            "PANIC: %.1f°C >= %.0f°C — powering off immediately", temp, cfg.panic_c
        )
        _kuma_ping(cfg, "down", f"thermal panic {temp:.1f}C - powering off")
        run_cmd(["systemctl", cfg.shutdown_action])
        return True, True
    if action == "shutdown":
        logger.critical(
            "SHUTDOWN: %.1f°C sustained (>= %.0f°C) — %s",
            temp,
            cfg.shutdown_c,
            cfg.shutdown_action,
        )
        _kuma_ping(cfg, "down", f"thermal shutdown {temp:.1f}C sustained")
        run_cmd(["systemctl", cfg.shutdown_action])
        return True, True
    if action == "shed":
        logger.critical(
            "SHEDDING LOAD at %.1f°C sustained (>= %.0f°C) — stopping: %s",
            temp,
            cfg.shed_c,
            " ".join(cfg.shed_units),
        )
        _kuma_ping(cfg, "down", f"thermal shed {temp:.1f}C sustained")
        run_cmd(["systemctl", "stop", "--no-block", *cfg.shed_units])
        return True, shutdown_done
    if action == "warn":
        logger.warning(
            "Thermal warning: %.1f°C sustained for %d samples (shed at %.0f°C)",
            temp,
            cfg.sustain,
            cfg.shed_c,
        )
    return shed_done, shutdown_done


def run_watchdog() -> None:
    cfg = load_config()
    logger.info(
        "Thermal guardian: warn=%.0f shed=%.0f shutdown=%.0f panic=%.0f "
        "sustain=%d interval=%ds enforce=%s action=%s units=%s kuma=%s",
        cfg.warn_c,
        cfg.shed_c,
        cfg.shutdown_c,
        cfg.panic_c,
        cfg.sustain,
        cfg.interval_s,
        cfg.enforce,
        cfg.shutdown_action,
        ",".join(cfg.shed_units),
        "configured" if cfg.kuma_push_url else "off",
    )
    sd_notify("READY=1")

    above: dict[str, int] = {}
    shed_done = False
    shutdown_done = False
    last_throttled: int | None = None
    tick = 0
    heartbeat_every = max(1, round(60 / cfg.interval_s))

    while True:
        tick += 1
        sd_notify("WATCHDOG=1")

        temp = read_temp()
        if temp is not None:
            # Keep a once-a-minute history (it is what makes thermal trends
            # visible after the fact) and always log anything at/above warn.
            if temp >= cfg.warn_c:
                logger.warning("CPU Temp: %.1f°C", temp)
            elif tick % heartbeat_every == 0:
                logger.info("CPU Temp: %.1f°C", temp)

            if cfg.enforce and not shutdown_done:
                action = evaluate(temp, above, shed_done, shutdown_done, cfg)
                if action:
                    shed_done, shutdown_done = act(
                        action, temp, cfg, shed_done, shutdown_done
                    )

            # Re-arm the shed level only after a genuine cooldown, so a later
            # heat event can shed again without oscillating around the threshold.
            if shed_done and temp < cfg.shed_c - HYSTERESIS_C:
                shed_done = False

        # Latched bits stay set until reboot, so only report on change.
        throttled = parse_throttled(get_throttled_status())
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

        time.sleep(cfg.interval_s)


if __name__ == "__main__":
    run_watchdog()
