# Host change log — Raspberry Pi 4 (`pi4`)

A running record of every change made to the Pi, newest first. This repo holds
the source for host-side scripts and units; this file records what was actually
applied, when, and how.

**Legend**

- `[repo]` — authored here and committed (see `git log` for the diff)
- `[host]` — applied directly on the Pi
- `(reconstructed)` — rebuilt after the fact from host timestamps, shell history
  and the journal, so ordering and dates are approximate

**Sources:** the host's `journalctl` sudo audit (earliest retained entry
2026-12-31 20:14), `/home/data/.bash_history`, unit-file mtimes in
`/etc/systemd/system`, directory timestamps under `/home/data`, and this repo's
`git log`. The journal retains only ~24 h, which is why everything before
2026-12-31 is reconstructed.

---

## 2027-01-01

### Thermal fail-safes

- `[repo]` `pi-watchdog.py` rewritten from a passive logger into a thermal
  guardian with graduated escalation: warn 75 °C → shed load 82 °C → graceful
  poweroff 88 °C → panic 92 °C. Reads the kernel thermal zone (not `vcgencmd`),
  a failed sensor read never triggers an action, `shed` re-arms only after a
  5 °C cooldown, and `shed` deliberately spares ssh/tailscale/cloudflared/
  pihole/uptime-kuma so the host stays reachable. Commits `1181914`, `d5303da`,
  `d9efc3c`.
- `[repo]` `pi-watchdog.service` added — `Type=notify` + `WatchdogSec=120` so a
  wedged guardian is restarted rather than leaving the host unwatched.
- `[host]` Unit installed to `/etc/systemd/system/` and service restarted.
  **Guardian is active and enforcing** (`PI_WATCHDOG_ENFORCE=1`), thresholds
  75/82/88/92 with a 60 s persistence window.

### Azure cold-storage backups

- `[repo]` `maintain_db.py`: added `arena.db` and `oi.db` to the default set;
  added `--upload-remote` / `--upload-keep` (append-only `rclone copy`, remote
  pruned to 7 per database, capped at 200 deletions per run); fixed a temp-file
  sidecar leak that left `.<name>.db.tmp-{wal,shm}` behind on every run.
- `[repo]` `install_sqlite_timer.sh`: the unit now performs the upload, with
  `TimeoutStartSec=2h` (systemd's 90 s default would have killed a large upload
  mid-transfer), `Environment=HOME=/home/data`, and a 512 M memory ceiling.
- `[host]` `maintain_db.py` deployed to `/home/data/`; `sqlite-maintain.service`
  and `.timer` reinstalled.
- `[host]` **1.12 GiB seeded into `azcold:rpi4-backups/sqlite`** (21 objects) via
  the first run of the new unit.
- `[host]` `rclone-azcold.service` added — mounts `azcold:rpi4-backups` at
  `/home/data/azcold-mount` (FUSE, `--vfs-cache-mode writes`, 512 M cache).
- `[host]` **Retention corrected for the Cold tier.** The storage account's
  default tier is Cold, which has a 90-day minimum, but the unit first pruned
  remote backups at 7 days — so every nightly prune incurred an early-deletion
  charge of ~$0.137/month, roughly 11x the storage cost itself. Remote retention
  is now `--upload-keep 100` (outside the 90-day window, 10-day margin):
  ~$0.166/month total, so about the same cost but with 100 days of history
  instead of 7.

### Host hygiene

- `[host]` `cups.service` / `.socket` / `.path` disabled — a print stack on a
  headless server.
- `[host]` journald capped via `/etc/systemd/journald.conf.d/99-cap.conf`
  (`SystemMaxUse=200M`). It was uncapped, so it defaulted to ~10 % of the 29 G
  card.
- `[host]` `rpi-zram-writeback.timer` disabled and both it and the service
  masked. The unit had been failing on every run: zram0 has `backing_dev=none`,
  so `echo idle > /sys/block/zram0/writeback` always returned `EINVAL`.
- `[host]` `lighter.service` removed — superseded by `drain-lit.service`, and
  its definition pointed at the pre-`sites/` layout.
- `[host]` Removed a stray literal `EOF` line from the end of
  `drain-eyes.service` and `drain-dir.service` (an unprocessed heredoc artifact
  that systemd was logging as "Missing '='") .
- `[host]` Removed 42 orphaned `.<name>.db.tmp-*` sidecars from
  `/home/data/backups/sqlite`, plus a leaked 208 MB `/tmp/lit-duckdb-snap-*.db`
  from a crashed build (`/tmp` is tmpfs, so that was 208 MB of held RAM).
- `[host]` Stopped an idle `codex app-server` daemon (nothing had it open) and
  deleted its byte-identical duplicate release plus stale plugin staging —
  reclaimed ~580 MB of SD card. The installed `codex` CLI is untouched; CI
  autofix still resolves it.

- `[host]` Deregistered the stale **offline** `pi4` runner (id 2) from
  `cjs675/ci-tester` on GitHub. The `lit-explorer` runner is untouched. Only the
  orphaned systemd unit is left on the Pi — see open items.

- `[host]` Applied this log's follow-ups: reinstalled `sqlite-maintain.service`
  with `--upload-keep 100`; restarted `rclone-azcold.service` so the mount loads
  the rotated key (verified with a real read, since the 72 h directory cache had
  been disguising it); and removed the orphaned `ci-tester` unit. The Pi now runs
  a single registered runner, `lit-explorer`.

### Credential remediation (Azure storage key)

- `[host]` The `azcold` account key (`cjsilvacold2027`) was found in plaintext in
  shell history on **two** machines — the Pi's `~/.bash_history` and the Mac's
  `~/.zsh_history` — both from the original
  `rclone config create azcold azureblob account=… key=…` invocation.
- `[host]` Scrubbed both history files (one line each) and deleted the
  `.pre-scrub.bak` copies taken while editing, since they held the secret.
- `[host]` Added recurrence guards: `HISTIGNORE` in the Pi's `~/.bashrc`, and
  `HISTORY_IGNORE` + `setopt HIST_IGNORE_SPACE` in the Mac's `~/.zshrc`.
- `[host]` **Rotated the account key, zero-downtime rolling:** regenerated the
  then-unused `key2`, repointed both rclone configs at it, verified both
  machines, then regenerated the leaked `key1` so the exposed value is dead
  (verified by hash). Both machines re-verified after propagation.

### Repository

- `[repo]` Dropped dead `db-maintenance.py` and stale `lighter.service`; added
  `.gitignore` for `__pycache__`.

---

## 2026-12-31

- `[host]` `gpu-market.service` added (`gpu.drainsystems.dev`).
- `[host]` **SIGBUS incident.** Deploying the DuckDB wallet rollup put
  `drain-lit` into a crash-loop (`status=7/BUS`, ~2 s uptime per attempt). Root
  cause: DuckDB's bundled SQLite attached the *live* WAL-mode database while the
  same process's `sqlite3` connections read and wrote it — two independent
  SQLite instances sharing one `-shm` mapping. Fixed by scanning a private
  snapshot. Fix landed on disk 13:08; `drain-lit` restarted 15:49, so it is
  live. Post-mortem: `lit-explorer/docs/incidents/2026-12-31-pi4-sigbus-duckdb.md`.
- `[host]` App-side performance work recorded in the same post-mortem: covering
  indexes for the 15 s enrichment scan (2.86 s → 0.41 s), batched arena
  leaderboard rebuild (47.4 s → 31.9 s), and the arena refresh moved into a
  child process so it stops holding the GIL (p95 441 ms → 22 ms).
- `[host]` CI moved off the Pi onto GitHub-hosted runners; the `ci-tester`
  runner service was stopped and its repo removed. **Its unit file is still
  present** — see open items.
- `[repo]` `a991244` sysctl memory/IO tuning script + SQLite/DuckDB maintenance
  script.

---

## 2026-12-29

- `[host]` Beszel hub and agent added (00:51, 00:59) — `beszel.drainsystems.dev`.
- `[host]` Gitea installed via `install_gitea.sh` (13:45).
- `[host]` Uptime Kuma installed on :3001 via `install_uptime_kuma.sh` (14:50).
- `[host]` Second self-hosted runner for `lit-explorer` (15:57) — this is the
  runner the autofix workflow uses.
- `[host]` `pi4-ops` cloned to `~/pi4-ops`; zram swap configured
  (`zram-setup.sh`); `/mnt/ramdisk` (512 M tmpfs) added to `/etc/fstab`; sysctl
  tuning applied (`tune-sysctl.sh` → `/etc/sysctl.d/99-pi4-ops.conf`);
  `lighter.service` installed and then disabled; first `pi-watchdog.service`.
  `(reconstructed)`
- `[repo]` Initial commit `862d932`; task 1-4 scripts `09500ee`.

---

## 2026-12-28

- `[host]` Cloudflare Tunnel `cf-main.service` (21:07).
- `[host]` `drain-ink.service` and `drain-lit.service` (21:35).
- `[host]` Pi-hole (`pihole-FTL`, 21:50).
- `[host]` `ci-tester` runner installed (22:48). Later removed. `(reconstructed)`

---

## 2026-12-23

- `[host]` Base Raspberry Pi OS install: user `data`, sshd, NetworkManager,
  Avahi, display-manager, timesyncd. `(reconstructed)`

---

## Open items

1. `[host]` **Hardware is still on shared public WiFi and passively cooled.**
   `wlan0` carries everything while `eth0` has no carrier, so wiring it needs
   both a second cable and a switch. Both items are tracked in the `lighter`
   repo's incident post-mortem §7. Ethernet is the single biggest win: ~34 Mbps
   now against ~450 Mbps wired.

2. `[host]` **Check the Azure for Students credit expiry.** Student credit is
   typically valid 12 months, and when it lapses the subscription can be disabled
   and the storage account's contents deleted — taking the offsite backups with
   it. The budget is not the risk: the whole pipeline runs at roughly
   $0.17/month, so $56 covers it for years. The expiry date is. (Not readable
   from the CLI here — the Consumption API returns `None` for cost on this
   subscription and no budgets are configured.)

3. `[repo]` **Decide the `arena_worker` refresh interval.** It runs every 120 s
   (`stop_event.wait(120.0)` in `lighter`'s `server.py`) and now measures ~65 s
   wall / ~40 s CPU per cycle — roughly double the post-mortem's 31.9 s, most
   likely from database growth — making it the largest sustained CPU consumer on
   the box. Lengthening the interval is the cheapest lever. Note a persistent
   worker would save nothing: spawn plus import measures ~85 ms, 0.3% of the job.

