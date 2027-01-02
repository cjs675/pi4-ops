# Rebuild procedure — Raspberry Pi 4 (`pi4`)

Full host rebuild from bare metal, using only: this repo, the quarterly
config tarball in Azure (`azcold:rpi4-backups/config/`), the nightly SQLite
backups (`azcold:rpi4-backups/sqlite/`), and items held on the operator's Mac.
`CHANGELOG.md` is the chronological record of how the host was built; this
file turns it into an ordered procedure.

**Secrets are never in the tarball.** Recreate each from the Mac/password
manager at the step noted.

---

## 0. Prerequisites (from the Mac)

- [ ] Spare microSD (≥32 GB, high-endurance) or USB SSD
- [ ] Genuine 5 V/3 A Pi PSU; ethernet cable if available
- [ ] `~/.ssh/pi4_ed25519` private key (SSH to the Pi as user `data`)
- [ ] Azure storage account key for `cjsilvacold2027` (password manager)
- [ ] Uptime Kuma push URL/token for `pi-watchdog` alerts (optional)
- [ ] Cloudflare Tunnel credentials for `pi4-main` (recreate via dashboard
      if the credential JSON is lost)

## 1. Base OS

1. Flash Raspberry Pi OS Lite (64-bit) with Raspberry Pi Imager:
   user `data`, SSH enabled with the `pi4_ed25519` **public** key authorized,
   hostname `pi4`, Wi-Fi or ethernet per site setup.
2. First boot, then:
   ```bash
   sudo apt-get update && sudo apt-get upgrade -y
   sudo apt-get install -y git unattended-upgrades rclone fuse3 sqlite3
   sudo systemctl enable --now unattended-upgrades
   ```
3. Add `psi=1` to `/boot/firmware/cmdline.txt` (enables kernel pressure-stall
   info required by `systemd-oomd`), then reboot once, later in the process.

## 2. Recreate cloud access (secrets, from the Mac/password manager)

```bash
rclone config create azcold azureblob account=cjsilvacold2027 key=<KEY>
rclone lsd azcold:    # expect: macmini-offload, rpi4-backups
tailscale up          # re-authenticate; do NOT advertise as exit node
```

## 3. Restore configuration

1. Download the newest config tarball + manifest from
   `azcold:rpi4-backups/config/` and verify its SHA256.
2. Unpack as root over `/` (it contains `etc/systemd/system/...`,
   `etc/fstab`, `boot/firmware/...`, `home/data/pi4-ops/...`, etc.):
   ```bash
   sudo tar xzf pi4-config-<stamp>.tar.gz -C /
   ```
3. Recreate the excluded secrets:
   - `/etc/default/pi-watchdog-kuma` (mode 600):
     `PI_WATCHDOG_KUMA_PUSH_URL=https://<kuma>/api/push/<token>`
   - Cloudflare Tunnel credentials for the `cf-main` unit
   - SSH keys are already in place from Imager (step 1)
4. Reboot (applies `psi=1`, fstab tmpfs, sysctl drop-ins).

## 4. Restore data and applications

Order matters: data last, services after data exists.

1. Clone/check out applications per `CHANGELOG.md` timeline
   (`lighter`, `ink`, `eyes`, `gpu-market`, `drainDir` under
   `/home/data/sites/`, plus their venvs via `uv sync`).
2. Install stack pieces from the repo’s install scripts as needed:
   `install_gitea.sh`, `install_uptime_kuma.sh`, `install_sqlite_timer.sh`
   (in the restored `~/pi4-ops` / home copies), Pi-hole, Beszel.
3. Restore databases **before** starting app services:
   ```bash
   rclone copy azcold:rpi4-backups/sqlite ~/backups/sqlite
   # copy the newest backup per DB into its data dir, e.g.
   cp ~/backups/sqlite/lighter__lit__<newest>.db ~/sites/lighter/data/lit.db
   ```
   The arena cache (`arena.db`) restores its persisted events/checkpoints
   with it; if it is absent or stale, the next refresh rebuilds them.
4. Install systemd units from the restored `/etc/systemd/system` tree:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now pi-watchdog systemd-oomd \
       pi4-config-backup.timer sqlite-maintain.timer rclone-azcold.service
   sudo systemctl enable --now drain-lit drain-ink drain-eyes drain-dir \
       gpu-market cf-main gitea uptime-kuma pihole-FTL beszel-hub beszel-agent
   ```

## 5. Verify

- [ ] `systemctl --failed` → 0 units
- [ ] `curl -fsS http://127.0.0.1:8080/` → HTTP 200 (and 8081/8090/8095/8100)
- [ ] `journalctl -u pi-watchdog -n 5` → guardian line with `enforce=True`
- [ ] `systemctl list-timers` → `sqlite-maintain.timer` (03:30) and
      `pi4-config-backup.timer` (quarterly) armed
- [ ] `systemctl is-active systemd-oomd` → active (after the `psi=1` reboot)
- [ ] `ls /home/data/azcold-mount/` works (mount authenticated with new key)
- [ ] `vcgencmd measure_temp` and `get_throttled` recorded as the new baseline
- [ ] Sites reachable through the Cloudflare Tunnel

## 6. Notes

- **Never restore `rclone.conf` from the tarball** — it is excluded by design;
  step 2 recreates it. If the Azure key must be rotated again, follow the
  zero-downtime sequence recorded in `CHANGELOG.md` (2027-01-01).
- The quarterly tarball is a *configuration* backup, not a disk image.
  Data recovery comes from `azcold:rpi4-backups/sqlite`.
- After any rebuild, append a dated entry to `CHANGELOG.md`.
