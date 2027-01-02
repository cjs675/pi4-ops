# Handoff — Pi 4 host (`pi4`): state, security, performance, optimizations

**Snapshot taken:** 2027-01-01 ~21:53 EST · **Companion docs:** `CHANGELOG.md`
(full dated record), `REBUILD.md` (bare-metal recovery), `BASELINE.md`
(original optimization goals). Repo: `cjs675/pi4-ops`.

---

## 1. TL;DR

A Raspberry Pi 4 (8 GB) runs six production sites behind a Cloudflare Tunnel,
a GitHub Actions self-hosted runner, Gitea, Uptime Kuma, and Pi-hole. It is
**healthy, hardened, and backed up**: 0 failed units, key-only SSH, thermal
fail-safes armed, memory caps + oomd enforced, nightly verified SQLite backups
in Azure Cold Storage, and a quarterly configuration tarball. The remaining
risks are physical (single microSD, shared public Wi-Fi, passive cooling, no
UPS) plus one pending product decision (hot-window retention).

## 2. Device and current state

| Item | State |
|---|---|
| Hardware | Pi 4B rev 1.4, 8 GB RAM (7.6 GiB usable), 32 GB microSD (29G, 58% used) |
| OS / kernel | Raspberry Pi OS (Debian), kernel `6.18.65+rpt-rpi-v8` |
| Network | `wlan0` on shared public AP (`WhiteSky-TheReef`, 5 GHz, ~34 Mbps measured); `eth0` no carrier; Tailscale node (advertises exit node — see §7) |
| Default route | `10.184.168.129 dev wlan0` |
| Power/thermal at snapshot | 67–69 °C, 0.916–0.926 V, `throttled=0x0` (post-reboot) |
| Load/memory | Load ~1 steady-state (higher transiently at boot); ~6 GiB available; zram swap 2 GiB, unused |
| Uptime at snapshot | 6 min (just rebooted for `psi=1` + `cgroup_enable=memory`) |

### Services

| Service | Exposure | Notes |
|---|---|---|
| `drain-lit` (lit.drainsystems.dev) | loopback :8080 via Cloudflare Tunnel | Largest app; arena worker child process |
| `drain-ink`, `drain-eyes`, `drain-dir`, `gpu-market` | loopback :8081/:8090/:8095/:8100 via tunnel | |
| `cf-main` | outbound tunnel only | All sites behind it |
| `gitea` | `*:3000` (LAN/Tailnet) | Check self-registration remains disabled |
| `uptime-kuma` | `*:3001` | Push monitors incl. thermal guardian |
| `pihole-FTL` | :53 everywhere, admin :80/:443 | LAN DNS |
| `beszel-hub` / `beszel-agent` | monitoring | |
| `actions.runner...lit-explorer.pi4` | self-hosted CI/autofix runner | Capped 512M/50% CPU; only registered runner |
| `rclone-azcold` | FUSE mount of `azcold:rpi4-backups` at `~/azcold-mount` | 512M VFS cache |
| `pi-watchdog` | thermal guardian (root) | See §5 |
| `tailscaled`, `ssh`, `cron`, `avahi-daemon` | infra | Avahi is load-bearing (`pi4.local`); `systemd-resolved` inactive |

## 3. Security posture

**In place**

- SSH: publickey only (`passwordauthentication no`, kbd-interactive off),
  root key-only, `MaxAuthTries 6`, dedicated key `~/.ssh/pi4_ed25519` (private
  half on the operator’s Mac only).
- App services bind loopback; public traffic arrives via Cloudflare Tunnel.
- Secrets hygiene: Azure storage key was found in shell history on **both**
  the Pi and the Mac — scrubbed, **rotated zero-downtime** (secondary-first),
  verified dead. History guards added (`HISTIGNORE` / `HISTORY_IGNORE`).
  `rclone.conf` mode 600; Kuma token only in root-only
  `/etc/default/pi-watchdog-kuma`.
- Backups exclude secrets by design (config tarball); secrets are recreated
  during rebuild per `REBUILD.md`.
- Updates: `unattended-upgrades` active; 0 pending at snapshot.
- Azure: storage account `cjsilvacold2027` (Standard_LRS, Cold tier by
  default), container `rpi4-backups`. **No budget/expiry guardrail** — see §7.

**Known gaps**

- Gitea/Kuma bind all interfaces; safety depends on there being no router
  port-forward. Verify Gitea self-registration is disabled.
- Tailscale exit-node advertisement is still on (nothing routes through it
  today; if a device selects it, traffic hairpins over 34 Mbps Wi-Fi).
- No egress firewall audit was performed; Pi-hole DNS is LAN-wide by design.

## 4. Performance: findings and optimizations applied

**Binding constraints (measured):** shared Wi-Fi (~34 Mbps vs ~450 Mbps wired),
microSD random I/O, passive cooling (soft thermal limit hit once since prior
boot; steady 65–70 °C near idle). CPU/RAM are *not* bound (75–83% idle,
5–6 GiB available).

| Work | Before | After | How |
|---|---:|---:|---|
| Arena refresh (full) | 37.8 s | **~16 s steady-state** | Compute opts 20.5→5.6 s (sorted buckets, bisect slicing, presorted collapse, deferred curves, O(1) market mix, rolling-hour early exit); compact tuple loader (dicts eliminated); persisted events + checkpoints (all-time now O(new trades)) |
| Arena scheduling | every ~158 s | every ~316 s | Wait 120→300 s; served-cache TTL 300→600 s |
| SQLite cache sizing | suspected bottleneck | — | Measured 2/8/32/64 MiB + mmap: no benefit; workload is one sequential scan + Python simulation. **No change made** |
| Rust rewrite (earlier attempt) | slower | — | `list[dict]` boundary cost. C prototype later matched exactly and ran ~60× on the kernel, but array-building capped total gain ~20%; not productionized |
| DuckDB arena path | — | not used for arena | Prior measurement: 2.1× slower (12 full scans); used for wallet stats/snapshots instead |

**Scaling position:** trade history grows ~83k/day. All-time arena cost is now
incremental; rolling windows are capped at a 30-day hot slice. Remaining
linear term is the events table itself (372k events at snapshot) for
rebuilds/curve reconstruction — acceptable for years at current growth.

## 5. Failsafes (what protects the box)

| Layer | Mechanism | Trigger / notes |
|---|---|---|
| Thermal guardian (`pi-watchdog.py`, root) | Graduated escalation, 10 s samples, 60 s persistence (panic immediate) | warn 75 °C (log) → **shed** app units 82 °C (keeps ssh/tailscale/Kuma) → graceful poweroff 88 °C → panic poweroff 92 °C. 5 °C re-arm hysteresis. Kuma `down` push on shed/shutdown/panic. Sensor-read failure never triggers action |
| Guardian self-supervision | `Type=notify` + `WatchdogSec=120` | Wedged guardian is restarted by systemd |
| Hardware watchdog | BCM2835, `state=active`, 60 s timeout | Armed via systemd runtime watchdog |
| OOM (userspace) | `systemd-oomd` socket+service active | Needs PSI (`psi=1`) + memcg (below). Default pressure policy; `ManagedOOMPreference` not yet tuned |
| OOM (per-service) | `MemoryMax` caps (now enforced — see below) | lit 768M, ink 256M, eyes 200M, gpu 256M, gitea 450M, kuma 400M, runner 512M, watchdog 96M, drain-dir 128M, cf-main 256M, beszel 256M/128M, pihole 256M, rclone 768M |
| Crash-loop backoff | Drop-ins on app units (e.g. lit: 5 starts/300 s, 30 s restart delay) | Prevents CPU-pinning crash loops |
| Kernel cmdline hardening | `psi=1 cgroup_enable=memory cgroup_memory=1` | **History:** firmware default `cgroup_disable=memory` silently nullified all `MemoryMax` caps and blocked oomd until fixed 2027-01-01 |
| Backups | nightly SQLite (verified `quick_check`, Azure Cold, keep 100) + quarterly config tarball (Azure, keep 2 local) | Restore path in `REBUILD.md` |
| Journal | `SystemMaxUse=200M` | Was uncapped (~10% of fs) |

**Backoff caveat:** after 5 fast failures systemd stops trying for 300 s —
always `systemctl reset-failed <unit>` before iterating on a crash-loop.

## 6. Operations cheat-sheet

```bash
# Health
systemctl --failed --no-pager
vcgencmd measure_temp; vcgencmd get_throttled
cat /proc/pressure/memory
journalctl -u pi-watchdog -n 20 --no-pager

# Thermal recovery (after a shed): fix cooling, restart apps, tell Kuma
sudo systemctl restart drain-lit drain-ink drain-eyes drain-dir gpu-market
sudo bash -c 'set -a; . /etc/default/pi-watchdog-kuma; curl -s "$PI_WATCHDOG_KUMA_PUSH_URL?status=up&msg=recovered"'

# Backups
systemctl start sqlite-maintain.service        # DB backup + Azure upload (nightly 03:30)
~/pi4-ops/backup-config.sh                      # config tarball (quarterly 04:00, timer-armed)
rclone lsf azcold:rpi4-backups/sqlite/          # verify offsite copies
rclone lsf azcold:rpi4-backups/config/

# Logs
journalctl -u drain-lit -f
journalctl -u pi4-config-backup -n 50 --no-pager
```

**Timers:** `sqlite-maintain` daily 03:30 · `pi4-config-backup` quarterly
(Jan/Apr/Jul/Oct 1, 04:00) · `apt-daily{,-upgrade}` · `fstrim` weekly.

## 7. Open items (priority order)

1. **microSD single point of failure** — no wear telemetry exposed for SD;
   schedule high-endurance replacement, or move boot/data to USB SSD.
2. **Ethernet + switch** — removes the 34 Mbps shared-Wi-Fi ceiling and the
   `brcmf_cfg80211_scan` journal spam; single biggest reliability win.
3. **Fan** — guardian reacts to heat; a ~$10 GPIO fan prevents it.
4. **Azure credit expiry** — student credit typically 12 months; when it
   lapses the subscription/storage can be deleted with the backups inside.
   Burn rate (~$0.17/mo) is a non-issue; expiry is the risk. Not CLI-readable.
5. **Retention horizon decision** — hot window 30/90/180 days and whether
   “all-time” survives rolloff via archive aggregates (see
   `docs/handoffs/2027-01-01-arena-incremental-refresh.md` in `lighter`).
6. **Minor hardening** — set `ManagedOOMPreference=avoid` on ssh/tailscaled/
   pihole-FTL; remove Tailscale exit-node advertisement; confirm Gitea
   self-registration off; consider UPS (power loss is the classic SD-corruption trigger).
7. **Known code follow-ups** — `_duckdb_snapshot` temp-file leak on crash
   (unlink-after-attach + startup sweep); rebuild/late-trade drills from the
   handoff doc.

## 8. Source of truth map

| Concern | Source |
|---|---|
| What changed, when, how | `CHANGELOG.md` (this repo) |
| Bare-metal recovery | `REBUILD.md` |
| Arena scaling deep-dive | `lighter/docs/handoffs/2027-01-01-arena-incremental-refresh.md` |
| SIGBUS post-mortem + perf history | `lighter/docs/incidents/2026-12-31-pi4-sigbus-duckdb.md` (§7a–7g) |
| Guardian logic | `pi-watchdog.py` + `pi-watchdog.service` |
| DB backup logic | `~/maintain_db.py` on the Pi (deployed copy; see §7 hygiene) |
| Config backup logic | `backup-config.sh` |
