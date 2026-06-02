# Phase 6 — Scheduling & RPi deployment: Plan

Numbered task groups, executed in order. Each group ends in a verifiable state. Steps marked **[Pi]** run on the Raspberry Pi over SSH; **[dev]** run on the dev PC; **[repo]** are file changes committed from the dev PC.

## 1. Roadmap update [repo]
- Refresh [../roadmap.md](../roadmap.md) Phase 6 bullets to reflect the agreed scope: Pi OS **Lite** + SD boot today (NVMe later), `git clone`-based deploy, `scripts/run_cron.sh` + `scripts/run_replies.sh` wrappers, two cron entries (digest + replies), logrotate config under `deploy/`, timezone `Europe/Amsterdam`, one-off `* * * * *` verification then revert, README "Deployment" section including SD→NVMe migration and reboot/power-loss behavior subsections.

## 2. Flesh out `scripts/run_cron.sh` [repo]
Replace the Phase 0 stub with:
- `#!/usr/bin/env bash`
- `set -euo pipefail`
- Resolve repo root from `${BASH_SOURCE[0]}` (`SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$SCRIPT_DIR/.."`).
- Activate venv: `# shellcheck disable=SC1091` then `source .venv/bin/activate`.
- Load `.env` if present: `set -a; [ -f .env ] && . ./.env; set +a`.
- `LOG="${EMAILTRIAGE_LOG:-$HOME/.local/state/emailtriage/run.log}"`.
- `mkdir -p "$(dirname "$LOG")"`.
- `exec python -m emailtriage.main >> "$LOG" 2>&1`.
- `chmod +x scripts/run_cron.sh` committed.

## 3. New `scripts/run_replies.sh` [repo]
- Same shape as `run_cron.sh`, with the last line `exec python -m emailtriage.replies >> "$LOG" 2>&1`.
- Same default log path so a single `tail`/`jq` covers both flows.
- `chmod +x scripts/run_replies.sh` committed.

## 4. Logrotate config [repo]
New file `deploy/logrotate.emailtriage`:
```
__LOG_PATH__ {
    daily
    rotate 14
    compress
    missingok
    notifempty
    copytruncate
    su __USER__ __USER__
}
```
- `__USER__` and `__LOG_PATH__` are placeholders the README instructs the operator to substitute with real values when copying to `/etc/logrotate.d/emailtriage`.
- `su` line is required because the log lives under `$HOME` (not `/var/log`).

## 5. README "Deployment" section [repo]
Add a new "## Phase 6 — Deployment (Raspberry Pi 5)" section at the bottom of `README.md`. Subsections in this order:

### 5.1 Hardware / OS assumptions
- Pi 5, 8 GB RAM.
- **Storage: SD card today.** NVMe migration happens later via the `rpi-clone` walkthrough in §5.12.
- **Raspberry Pi OS Lite, 64-bit, Debian 12 (bookworm)** — no desktop. Flash with `rpi-imager`, and in **Advanced options** before writing: enable SSH (password or pubkey), set the username and locale.
- First boot: connect via `ssh <user>@<pi-host>` from the dev PC. There is no local console workflow assumed.
- Always-on power.
- Network reachable: outbound to `api.telegram.org`, `accounts.google.com`, `oauth2.googleapis.com`, `gmail.googleapis.com`, IMAP providers (Yahoo/iCloud/Fastmail), `ollama.com` (install + model pull).

### 5.2 Pi prerequisites
```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y python3 python3-venv git jq logrotate curl
sudo timedatectl set-timezone Europe/Amsterdam
timedatectl status   # verify Local time / Time zone (CET or CEST depending on DST)
```

### 5.3 Ollama
```bash
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl enable --now ollama
ollama pull qwen2.5:3b
curl -s http://127.0.0.1:11434/api/tags | jq .   # smoke
```

### 5.4 Clone repo + venv
```bash
cd ~
git clone <repo URL> EmailTriage
cd EmailTriage
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 5.5 Transfer secrets from dev PC
On the dev PC:
```bash
PI=<user>@<pi-host>
scp .env                       "$PI":~/EmailTriage/.env
scp credentials.json           "$PI":~/EmailTriage/credentials.json
scp -r secrets/tokens          "$PI":~/EmailTriage/secrets/
scp -r secrets/imap            "$PI":~/EmailTriage/secrets/
```
(README spells out the full secret inventory and which Phase produced each.)

Verify on the Pi: `ls ~/EmailTriage/secrets/tokens/` and `ls ~/EmailTriage/secrets/imap/` show the expected files. Permissions: `chmod 600 ~/EmailTriage/.env ~/EmailTriage/credentials.json ~/EmailTriage/secrets/**/*.json`.

### 5.6 Manual dry run from the Pi
```bash
cd ~/EmailTriage
source .venv/bin/activate
python -m emailtriage.main
```
Expected: a digest message in the Telegram chat, exit code `0`, JSON-lines on stdout ending with `run_finished`. If anything fails, fix here — cron only multiplies problems.

### 5.7 Install cron entries
`crontab -e` adds:
```
0 7 * * *       /home/<user>/EmailTriage/scripts/run_cron.sh
*/5 7-22 * * *  /home/<user>/EmailTriage/scripts/run_replies.sh
```

### 5.8 One-off cron verification
Temporarily add a line:
```
* * * * *       /home/<user>/EmailTriage/scripts/run_cron.sh
```
Wait ~2 min. Check `tail -f ~/.local/state/emailtriage/run.log` for a fresh `run_started` / `run_finished` pair. A digest also lands in Telegram.

**Then `crontab -e` and remove that line.** This is non-optional — leaving it in would send the digest every minute.

### 5.9 Install logrotate config
```bash
sudo cp deploy/logrotate.emailtriage /etc/logrotate.d/emailtriage
sudo sed -i "s|__LOG_PATH__|/home/<user>/.local/state/emailtriage/run.log|; s|__USER__|<user>|g" /etc/logrotate.d/emailtriage
sudo logrotate -d /etc/logrotate.d/emailtriage   # dry-run: confirm rules parse, no errors
```

### 5.10 Verify reply path end-to-end
- Reply to the most recent digest in Telegram: `marcar #1 como lido`.
- Within ≤ 5 min, the reply handler tick acknowledges with `✅ 1 marcado como lido (#1)`.
- The corresponding email in the underlying mailbox is now read.
- `jq -r .event ~/.local/state/emailtriage/run.log | tail -20` shows `replies_run_started` → `ack_sent` → `replies_run_finished`.

### 5.11 Updating later
```bash
cd ~/EmailTriage
git pull
source .venv/bin/activate
pip install -r requirements.txt
```
Rollback: `git log --oneline -10`, then `git reset --hard <prev>`.

### 5.12 Storage migration (SD → NVMe) — run later, when the drive arrives
Pre-reqs: NVMe HAT physically installed, drive seated, Pi powered on, currently booted from SD.

```bash
sudo apt install -y rpi-clone
lsblk                          # confirm nvme0n1 (and its size) shows up
sudo rpi-clone nvme0n1         # interactive: confirm the target, type yes to proceed
```
Then set the boot order so the Pi prefers NVMe on next boot:
```bash
sudo raspi-config             # Advanced Options → Boot Order → "NVMe/USB Boot"
# or, equivalently, edit the EEPROM config directly:
# sudo rpi-eeprom-config --edit   # set BOOT_ORDER=0xf416
```
Shutdown, remove the SD card, power back on:
```bash
sudo shutdown -h now
# physically remove SD card, power cycle
ssh <user>@<pi-host>
findmnt /                      # expect /dev/nvme0n1p2 (or similar)
df -h /                        # confirm the new, larger filesystem
```
Smoke-tests after migration:
```bash
systemctl is-active ollama     # active
bash scripts/ollama_smoketest.sh
python -m emailtriage.main     # full digest still works
crontab -l                     # entries still present (persist with $HOME)
```
Nothing in the app needs to change: `~/EmailTriage`, the venv, `~/.local/state/emailtriage/run.log`, `~/.ollama/`, and the user crontab all live under `$HOME` and migrate cleanly.

### 5.13 Reboot / power-loss behavior
- **Policy:** if the Pi is off when 07:00 fires, that day's digest is silently missed. No catch-up. Next morning resumes normally.
- **Rationale:** mission says fail loud; silence in the chat is the alert. Phase 5's empty-day heartbeat means *zero* emails still produces a message, so a missing message means the run itself didn't happen.
- **What recovers automatically on reboot:**
  - `ollama.service` (systemd, enabled at install).
  - The cron daemon and the user crontab (the crontab persists in `/var/spool/cron/crontabs/<user>`).
  - `.env`, venv, secrets, Phase 5.5 state files (filesystem; survive reboot trivially).
  - Phase 5.5's 48 h staleness guard: if the Pi was off for more than two days, the reply handler refuses to act on stale digest references when it comes back.
- **What does NOT recover:** an in-flight `python -m emailtriage.main` interrupted by power loss is simply gone. The next 07:00 starts fresh.
- **Post-reboot operator checklist** (don't wait until next 07:00 to find out something broke):
  ```bash
  systemctl is-active ollama        # active
  crontab -l                        # both entries present
  timedatectl status                # Europe/Amsterdam
  cd ~/EmailTriage && source .venv/bin/activate
  python -m emailtriage.main        # full happy-path manual run
  ```

## 6. Pi provisioning [Pi] (operator follows §5 from README)
- Prereqs installed, timezone set.
- Ollama installed, model pulled, systemd enabled.
- Repo cloned, venv created, deps installed.
- Secrets transferred and permissioned.

## 7. Manual dry run from the Pi [Pi]
- `python -m emailtriage.main` from `~/EmailTriage` (venv active) succeeds. Digest lands in Telegram. Exit 0.
- `python -m emailtriage.replies` succeeds with no updates: exits 0, log shows `no_updates`.

## 8. Cron install + one-off verification [Pi]
- Add `0 7 * * *` digest line and `*/5 7-22 * * *` replies line via `crontab -e`.
- Add temporary `* * * * *` digest line.
- Wait ~2 min, confirm a real digest arrived in Telegram and `run.log` shows the run.
- **Remove the temporary line.** `crontab -l` shows only the two production entries.

## 9. Logrotate install [Pi]
- `sudo cp deploy/logrotate.emailtriage /etc/logrotate.d/emailtriage`.
- Substitute `__LOG_PATH__` and `__USER__` placeholders via the `sed` line from §5.9.
- `sudo logrotate -d /etc/logrotate.d/emailtriage` shows the rules parse with no errors.
- Optionally force a rotation now: `sudo logrotate -f /etc/logrotate.d/emailtriage`, then `ls -la ~/.local/state/emailtriage/` shows the rotated artifact.

## 10. Reply path verification [Pi + Telegram]
- Reply to the most recent digest: `marcar #1 como lido`.
- Within ≤ 5 min, ack message arrives. Underlying email marked read in the mailbox.
- `jq` over `run.log` confirms the `replies_run_*` events.

## 11. 07:00 production verification [Pi]
- Next morning: digest message lands in the Telegram chat at ~07:00 BRT.
- `tail` of `run.log` shows a clean `run_started` → `run_finished(exit_code=0)` for that timestamp.
- No `alert_failed` / `digest_send_failed` events.

## 12. Commit [repo]
- `git add` curated paths:
  - `scripts/run_cron.sh`
  - `scripts/run_replies.sh`
  - `deploy/logrotate.emailtriage`
  - `README.md`
  - `specs/roadmap.md`
  - `specs/2026-06-02-phase-6-rpi-deployment/`
- Commit message: `Phase 6: RPi deployment, cron wrappers, and logrotate config`.
