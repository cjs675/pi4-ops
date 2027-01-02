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

### Arena refresh duty cycle

- `[repo]` Raised the arena scheduled wait in `lighter` from 120 s to 300 s
  (`LIT_ARENA_REFRESH_INTERVAL_S`, commit `96e64eb`) and raised
  `DEFAULT_CACHE_TTL_S` from 300 s to 600 s so the served cache does not age out
  between scheduled refreshes. The loop period is therefore ~316 s: about 16 s
  of refresh plus a 300 s wait (see the follow-ups below).
- `[host]` Deployed only the two changed source files to the live checkout
  (its `server.py` predates the profile-prewarm work in Mac `main`, so the whole
  file was intentionally not copied) and restarted `drain-lit`. Service is active
  and returning HTTP 200.
- `[repo]` Re-measured the refresh cleanly at **37.8 s wall / 35.2 s user CPU**.
  Trade count has grown from 611k to 725,015 (+18.7%), almost exactly matching
  the 31.9 s → 37.8 s (+18.5%) duration increase, so there is no evidence of a
  regression. An earlier ~65 s sample was contaminated by concurrent diagnostic
  work. Phase split: ~9.5 s loading fills, ~5 s building the arena index, ~0.1 s
  side queries, and ~21 s of pure-Python leaderboard computation.
- `[host]` Measured SQLite `cache_size` at the default 2 MiB, 8 MiB, 32 MiB,
  64 MiB, and 32 MiB plus 256 MiB `mmap_size`. No material benefit: the SQLite
  phase is one sequential scan, the repeated side queries take only ~60 ms, and
  the majority of the refresh is Python after the data is loaded. No cache-size
  change was made.
- `[repo]` Profiling then showed the compute phase was dominated by repeated
  filtering/sorting, rolling-hour scans, market-mix scans, and curve
  construction for discarded candidates. Optimized those paths (commit
  `43ac636`): **compute 20.5 s → 5.6 s** and **full worker 37.8 s → 23.8 s** on
  the Pi, with existing batched-vs-individual parity tests passing.
- `[host]` Deployed the optimized `arena.py`/`alpha.py` and restarted
  `drain-lit` (active, HTTP 200).
- `[repo]` Replaced the refresh path's per-account fill dictionaries with
  compact tuples and a fused compact collapse+simulate (`f2e3afe`). Exact
  payload parity vs the dict path was verified on a static snapshot of the
  live DB (all 12 combinations).
- `[host]` Deployed the compact `arena.py`. Full worker refresh measured at
  **15.4 s** (was 37.8 s originally). Scheduled workers pick the new code up
  per spawn; restart `drain-lit` once to also load it in the server process
  for on-demand stale refreshes.
- `[repo]` All-time refresh now uses persisted collapsed events and
  per-account simulator checkpoints, built incrementally from a trade cursor
  (`4fde263`); rolling windows read a 30-day hot slice. Exact parity vs the
  dict implementation verified on a static snapshot of the live DB, including
  a checkpoint-resumed refresh (44.1 s cold build → 15.8 s resumed).
- `[host]` Deployed the events/checkpoints `arena.py` and restarted
  `drain-lit` (2027-01-01 21:12 EST, HTTP 200). Production `arena.db` now holds
  ~372k persisted events, ~2.5k checkpoints, and per-account stats, with the
  build cursor at the latest trade.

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

### Documentation

- `[repo]` Added `HANDOFF.md`: consolidated host state (security, performance,
  optimizations, failsafes, open items) as of the 2027-01-01 snapshot after
  the memcg/oomd reboot.

### Hardening: oomd, memory caps, guardian alerts, config backup

- `[host]` Installed and enabled `systemd-oomd`. Two kernel gates had to be
  opened first: `psi=1` (PSI) and `cgroup_enable=memory cgroup_memory=1`
  appended to `/boot/firmware/cmdline.txt` — the Pi firmware otherwise boots
  with `cgroup_disable=memory`, which also meant **prior `MemoryMax` caps were
  silently unenforced**. After reboot: PSI present, memory controller in
  `cgroup.controllers`/`subtree_control`, `systemd-oomd` socket+service active,
  per-service `memory.current` accounting live, caps now enforced.
- `[host]` Added generous `MemoryMax` drop-ins for the previously uncapped
  user services: `drain-dir` 128M, `cf-main` 256M, `beszel-hub` 256M,
  `beszel-agent` 128M, `pihole-FTL` 256M, `rclone-azcold` 768M. System units
  remain uncapped (normal); oomd covers their pressure.
- `[repo]` Thermal guardian now pushes a Uptime Kuma `down` alert on
  shed/shutdown/panic (best-effort, 5 s timeout, never blocks the guardian).
  The token-bearing URL lives only in root-only
  `/etc/default/pi-watchdog-kuma`, referenced from the unit via
  `EnvironmentFile=-`. Push URL configured (loopback) and test-pinged
  successfully (`{"ok":true}`); guardian logs `kuma=configured`. Recovery:
  after a shed, restart the app units, then ping the monitor `up`.
- `[repo]` Quarterly configuration backup: `backup-config.sh` tars systemd
  units/drop-ins, `/etc` config, firmware config, and this repo (secrets
  excluded), uploads to `azcold:rpi4-backups/config/` with manifest + SHA256.
  First tarball created and verified on Azure (177 entries).
- `[host]` `pi4-config-backup.timer` installed and enabled (next run
  2027-04-01 04:00, then quarterly).
- `[repo]` `REBUILD.md`: bare-metal rebuild procedure — base OS, secret
  recreation, tarball restore, DB restore from Azure, service enablement,
  verification checklist.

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


