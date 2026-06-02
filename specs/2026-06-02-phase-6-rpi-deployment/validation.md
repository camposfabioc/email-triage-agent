# Phase 6 — Scheduling & RPi deployment: Validation

Phase 6 is deployment, not code, so validation is mostly observational on the Pi. No new pytest cases — the existing suite stays green and is run from the Pi once to prove the venv is sound.

## Automated (on the Pi, in the venv)
- `python -m pytest -q` — full existing test suite green from the Pi's checkout. Proves the venv has all deps and matches the dev PC.
- `bash -n scripts/run_cron.sh && bash -n scripts/run_replies.sh` — both wrappers parse cleanly under `set -euo pipefail`.
- `sudo logrotate -d /etc/logrotate.d/emailtriage` — rules parse with no errors; the dry-run output shows the configured log path and rotation policy.

## Manual

### Pi prerequisites
- `cat /etc/os-release` shows Raspberry Pi OS Lite (Debian 12 / bookworm). No desktop packages installed.
- `findmnt /` shows the SD card device (e.g. `/dev/mmcblk0p2`) for the initial deployment — NVMe migration is a separate, later step.
- `python3 --version` ≥ 3.11.
- `timedatectl status` shows `Time zone: Europe/Amsterdam` (with `Local time` reflecting CET or CEST depending on DST).
- `systemctl is-active ollama` → `active`. `systemctl is-enabled ollama` → `enabled`.
- `curl -s http://127.0.0.1:11434/api/tags | jq '.models[].name'` lists `qwen2.5:3b`.

### Secrets in place
- `~/EmailTriage/.env` exists, mode `600`, contains all the env vars from Phase 1/2/4 (sanity-grep, don't print).
- `~/EmailTriage/credentials.json` present, mode `600`.
- `~/EmailTriage/secrets/tokens/<account>.json` exists for every entry in `GMAIL_ACCOUNTS`.
- `~/EmailTriage/secrets/imap/<account>.json` exists for every entry in `IMAP_ACCOUNTS` (if any).

### Manual entrypoint runs
- `python -m emailtriage.main` from `~/EmailTriage` (venv active):
  - Real digest message lands in the configured Telegram chat.
  - Stdout is JSON-lines; `… | jq -r .event` ends with `run_finished`.
  - Exit code `0`.
- `python -m emailtriage.replies` (no pending replies):
  - Exit code `0`, log emits `no_updates`, no message sent to the chat.

### Cron — one-off verification
- After adding the temporary `* * * * *` entry: within ~2 min, a fresh digest appears in Telegram **and** `~/.local/state/emailtriage/run.log` gains a `run_started` / `run_finished` pair with a new `run_id`.
- After removing the temporary entry: `crontab -l` shows only the two production lines (`0 7 * * *` digest, `*/5 7-22 * * *` replies). No further digests arrive until the next 07:00.

### Reply path
- Reply to the most recent digest in Telegram with `marcar #1 como lido`.
- Within ≤ 5 min, the bot responds with `✅ 1 marcado como lido (#1)`.
- The targeted email is marked read in the underlying mailbox (verified by opening the mailbox in a regular client).
- `jq -r 'select(.event | startswith("replies_")) | "\(.event)\t\(.run_id)"' ~/.local/state/emailtriage/run.log | tail -10` shows the expected sequence: `replies_run_started` → `ack_sent` → `replies_run_finished(exit_code=0)`.

### Empty-day heartbeat
- On the first morning with zero unread mail in the last 24 h: a single `EmailTriage — DD/MM/YYYY — 0 e-mails` message arrives with the `ACTION: 0 | FYI: 0 | NOISE: 0` footer. (Phase 5 behavior; Phase 6 just confirms it survives the cron path.)

### Log rotation
- `sudo logrotate -f /etc/logrotate.d/emailtriage` forces a rotation; `ls -la ~/.local/state/emailtriage/` shows `run.log` (truncated) plus `run.log.1` (or `.1.gz` after compress).
- After 14+ days of natural rotation, the oldest rotated file is no older than 14 days (spot-check whenever you next look — not a Phase-6 acceptance gate, just an expectation).

### 07:00 production run
- The morning after install: digest arrives in the chat at ~07:00 Europe/Amsterdam time (CET or CEST).
- `tail` of `run.log` confirms a `run_finished(exit_code=0)` event timestamped within a few seconds of 07:00 local.
- No `alert_failed`, `digest_send_failed`, or `account_fetch_failed` events for that run.

### Reboot / power-loss behavior (sanity check, not a release gate)
- `sudo reboot` from an SSH session; wait for the Pi to come back, SSH in.
- `systemctl is-active ollama` → `active` without manual intervention.
- `crontab -l` shows both production entries intact.
- `python -m emailtriage.main` succeeds (digest delivered, exit 0) — proves recovery is clean even though the reboot itself didn't trigger any catch-up.
- If the reboot happened to span 07:00: confirm no digest arrived for that slot and that the next morning's 07:00 run is normal. (Documented behavior, not a defect.)

### Storage migration (deferred — only validate when NVMe arrives)
- Pre-migration: `findmnt /` shows the SD card device.
- Run the `rpi-clone nvme0n1` walkthrough from README §5.12.
- Post-migration: `findmnt /` shows `/dev/nvme0n1p2` (or similar), `df -h /` shows the larger filesystem.
- `bash scripts/ollama_smoketest.sh` and `python -m emailtriage.main` both succeed from the new root with no config changes.
- `crontab -l` still shows both entries; next 07:00 run delivers a digest.

## Done when
- All automated checks above pass on the Pi.
- The Pi prerequisites and Ollama health checks all pass.
- Manual `python -m emailtriage.main` and `python -m emailtriage.replies` from the Pi each succeed.
- The one-off `* * * * *` cron entry produced a real digest, was then removed, and only the two production cron entries remain.
- A Telegram reply to the digest was acknowledged within ≤ 5 min and acted on in the underlying mailbox.
- Logrotate config is installed under `/etc/logrotate.d/emailtriage` and parses cleanly under `logrotate -d`.
- At least one real 07:00 cron run delivered a digest with exit code `0`.
- README has a "Deployment" section that an operator could follow from a blank Pi end-to-end.
- [../roadmap.md](../roadmap.md) Phase 6 bullets reflect the actual deliverables (run_replies wrapper, logrotate config under `deploy/`, timezone step, one-off verification + revert).
- Commit landed with the message specified in [plan.md](plan.md) §12.
