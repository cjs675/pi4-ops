# pi4-ops

Raspberry Pi 4 operations, hosting configurations, hardware optimizations, and system daemons.
Designed for self-hosted edge servers (e.g. running `lighter` / `lit motion` via SQLite + DuckDB).

## Contents
- `HANDOFF.md`: current host state — security posture, performance findings,
  optimizations applied, failsafes, open items. Start here.
- `CHANGELOG.md`: running log of every change applied to the Pi, newest first —
  read this first when picking the host back up.
- `REBUILD.md`: bare-metal rebuild procedure (config tarball + DB backups +
  secret recreation steps).
- `backup-config.sh` + `pi4-config-backup.{service,timer}`: quarterly
  configuration tarball to Azure Cold Storage (`azcold:rpi4-backups/config/`).
  Secrets are excluded by design; see `REBUILD.md`.
- `BASELINE.md`: Before-state analysis and goals for the Pi 4 host optimizations.
- `pi-watchdog.py` + `pi-watchdog.service`: thermal guardian — monitors CPU
  temperature and throttling flags, and enforces graduated fail-safes
  (warn → shed load → graceful poweroff → panic). Thresholds are `PI_WATCHDOG_*`
  environment variables; see the unit for the deployed values.
- `tune-sysctl.sh`: Kernel memory / dirty-page tuning (`/etc/sysctl.d/99-pi4-ops.conf`).
- `tmpfs-wal.md`: `tmpfs` staging notes — see the status block at the top; only
  the mount is in place, and the DuckDB half is deliberately not applied.
- `zram-setup.sh`: Manual zram swap setup. **Superseded** — zram is owned by
  `rpi-swap` (generated `dev-zram0.swap`) and running this script would fight it
  (`swapoff /dev/zram0`, `modprobe -r zram`). Kept only as a record.

Application units (`drain-lit.service`, etc.) live in the host's
`/etc/systemd/system`, not in this repo. `pi-watchdog.service` is the exception:
its source lives here and is installed to `/etc/systemd/system`.
