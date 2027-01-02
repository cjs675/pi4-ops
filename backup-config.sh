#!/usr/bin/env bash
# Quarterly host-configuration backup: tar the Pi's config (not secrets, not
# data) and push it to Azure Cold Storage next to the SQLite backups.
#
# Secrets are deliberately excluded (rclone.conf, the Kuma push token env
# file, SSH private keys, tunnel credential JSON). REBUILD.md documents how
# to recreate each one. Data itself is backed up separately by
# maintain_db.py --upload-remote azcold:rpi4-backups/sqlite.
set -euo pipefail

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${PI_CONFIG_BACKUP_DIR:-$HOME/backups/config}"
REMOTE="${PI_CONFIG_REMOTE:-azcold:rpi4-backups/config}"
KEEP_LOCAL="${PI_CONFIG_KEEP_LOCAL:-2}"
TARBALL="$OUT_DIR/pi4-config-$STAMP.tar.gz"
MANIFEST="$OUT_DIR/pi4-config-$STAMP.manifest.txt"

mkdir -p "$OUT_DIR"

SUDO=""
if sudo -n true 2>/dev/null; then
  SUDO="sudo -n"
fi

# Only include paths that exist; missing optional files must not fail the run.
candidates=(
  /etc/systemd/system
  /etc/systemd/journald.conf.d
  /etc/systemd/oomd.conf
  /etc/sysctl.d
  /etc/ssh/sshd_config
  /etc/ssh/sshd_config.d
  /etc/fstab
  /etc/crontab
  /etc/cron.d
  /boot/firmware/config.txt
  /boot/firmware/cmdline.txt
  /etc/rpi/swap.conf
  "$HOME/pi4-ops"
  "$HOME/maintain_db.py"
  "$HOME"/install_*.sh
  "$HOME/.cloudflared/config.yml"
)
paths=()
for p in "${candidates[@]}"; do
  [ -e "$p" ] && paths+=("$p")
done

echo "==> Writing $TARBALL"
# shellcheck disable=SC2086
$SUDO tar czf "$TARBALL" \
  --exclude='.git' \
  --exclude='__pycache__' \
  --warning=no-file-changed \
  "${paths[@]}"

sha256sum "$TARBALL" > "$TARBALL.sha256"
{
  echo "host: $(hostname)"
  echo "created_utc: $STAMP"
  echo "tarball: $(basename "$TARBALL")"
  echo "sha256: $(cut -d' ' -f1 "$TARBALL.sha256")"
  echo "size_bytes: $(stat -c %s "$TARBALL")"
  echo
  echo "contents:"
  tar tzf "$TARBALL" | sed 's/^/  /'
  echo
  echo "excluded (recreate per REBUILD.md):"
  echo "  ~/.config/rclone/rclone.conf (Azure storage key)"
  echo "  /etc/default/pi-watchdog-kuma (Kuma push token)"
  echo "  ~/.ssh/ (private keys live on the operator's Mac)"
  echo "  ~/.cloudflared/*.json (tunnel credentials)"
  echo "  Tailscale state (re-authenticate with tailscale up)"
} > "$MANIFEST"

echo "==> Uploading to $REMOTE"
rclone copy "$TARBALL" "$REMOTE" --transfers 1
rclone copy "$MANIFEST" "$REMOTE" --transfers 1
rclone copy "$TARBALL.sha256" "$REMOTE" --transfers 1
rclone lsf "$REMOTE" | grep -q "$(basename "$TARBALL")" || {
  echo "ERROR: tarball not found on remote after upload" >&2
  exit 1
}

echo "==> Pruning local backups (keep $KEEP_LOCAL)"
ls -t "$OUT_DIR"/pi4-config-*.tar.gz 2>/dev/null | tail -n +$((KEEP_LOCAL + 1)) | while read -r old; do
  rm -f "$old" "$old.sha256" "${old%.tar.gz}.manifest.txt"
done

echo "Done: $TARBALL -> $REMOTE/"
