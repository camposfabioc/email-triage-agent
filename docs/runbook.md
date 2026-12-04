# Runbook — Raspberry Pi deployment and operations

Target: Raspberry Pi 5 (8 GB), Raspberry Pi OS Lite 64-bit (Debian 12), always on.
Placeholders: `<user>` is the Pi login, `<pi-host>` its hostname or IP.
First read [setup.md](setup.md) to get credentials working on a development machine,
because the Pi is headless and cannot run the OAuth browser flow.

## 1. Install

```bash
# on the Pi
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y python3 python3-venv git jq logrotate curl
sudo timedatectl set-timezone Europe/Amsterdam      # cron uses local time

curl -fsSL https://ollama.com/install.sh | sh        # installs and enables ollama.service
ollama pull qwen2.5:3b

git clone https://github.com/camposfabioc/email-triage-agent.git ~/EmailTriage
cd ~/EmailTriage && python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt && pip install -e . --no-deps
```

Copy secrets from the development machine (never through git), then lock them down:

```bash
# on the dev machine
PI=<user>@<pi-host>
scp .env credentials.json "$PI":~/EmailTriage/
scp -r secrets/tokens "$PI":~/EmailTriage/secrets/       # and secrets/imap if used
# on the Pi
chmod 600 ~/EmailTriage/.env ~/EmailTriage/credentials.json
find ~/EmailTriage/secrets -type f -name '*.json' -exec chmod 600 {} +
```

Gmail tokens must carry the `gmail.modify` scope (needed for trash / mark-read / star
replies). Tokens minted with the old `gmail.readonly` scope must be re-created.

## 2. Verify by hand before scheduling

```bash
cd ~/EmailTriage && . .venv/bin/activate
python -m emailtriage.main       # expect a digest in Telegram, exit 0, last log event run_finished
python -m emailtriage.replies    # expect exit 0 (no_updates)
```

## 3. Schedule (cron)

`crontab -e` as `<user>`:

```
0 7 * * *       /home/<user>/EmailTriage/scripts/run_cron.sh
*/5 7-22 * * *  /home/<user>/EmailTriage/scripts/run_replies.sh
```

Both wrappers load `.env`, activate the venv and append JSON-lines to
`~/.local/state/emailtriage/run.log`. Check with `tail -f` and
`jq -c 'select(.event=="run_finished")' ~/.local/state/emailtriage/run.log | tail`.

## 4. Log rotation

```bash
sudo cp deploy/logrotate.emailtriage /etc/logrotate.d/emailtriage
sudo sed -i "s|__LOG_PATH__|/home/<user>/.local/state/emailtriage/run.log|; s|__USER__|<user>|g" \
    /etc/logrotate.d/emailtriage
sudo logrotate -d /etc/logrotate.d/emailtriage      # dry run
```

Daily, 14 rotations, compressed, `copytruncate` (the running process keeps its file handle).

## 5. Hardening

**Network watchdog** (`deploy/net-watchdog.sh`). Pings the default gateway every 5 minutes;
on failure it cycles `eth0`/`wlan0` via NetworkManager, and after 3 consecutive failures
(about 15 minutes) reboots, at most once an hour.

```bash
sudo install -m 755 deploy/net-watchdog.sh /usr/local/sbin/net-watchdog
echo '*/5 * * * * root /usr/local/sbin/net-watchdog' | sudo tee /etc/cron.d/net-watchdog
journalctl -t net-watchdog          # its log
```

**Persistent journal**, so a hang can be diagnosed after the reboot (`journalctl -b -1`):

```bash
sudo mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\n' | sudo tee /etc/systemd/journald.conf.d/50-persistent.conf
sudo systemctl restart systemd-journald
```

**Wi-Fi power save off** (if the Pi is on Wi-Fi):

```bash
printf '[connection]\nwifi.powersave = 2\n' | sudo tee /etc/NetworkManager/conf.d/wifi-powersave-off.conf
sudo systemctl restart NetworkManager
```

## 6. Update and roll back

```bash
cd ~/EmailTriage && git pull && . .venv/bin/activate && pip install -r requirements.txt
git log --oneline -5 && git reset --hard <good-commit>     # rollback
```

## 7. Failure policy

- **No catch-up.** If the Pi is down at 07:00 the digest for that day is skipped. The
  digest is also a heartbeat (it is sent on empty days), so silence means "investigate".
- The reply handler ignores digest state older than 48 h.
- Telegram failures during a run are retried with backoff; if the final send fails the
  run exits 1 and tries one plain-text alert.

## 8. Troubleshooting

| Symptom | Likely cause | Check / fix |
|---|---|---|
| No digest, Pi unreachable but powered | Wi-Fi link died silently | `journalctl -b -1`, `journalctl -t net-watchdog`; confirm watchdog and power-save settings above |
| `ConnectError` / `NameResolutionError` in `run.log` | Network was down during the run | Dates the outage; the watchdog should have recovered it |
| Every Gmail account fails with `TimeoutError` after about 180 s, Telegram and IMAP work | Broken upstream IPv6: Google's client tries IPv6 first and hangs | Prefer IPv4: append `precedence ::ffff:0:0/96  100` to `/etc/gai.conf` |
| `account_fetch_failed` with auth errors | Expired token or wrong scope | Re-run `scripts/gmail_auth.py` on the dev machine and copy `secrets/tokens/` again |
| Many items classified `[não classificado]` | Ollama down or timing out (fallback is NOISE) | `systemctl status ollama`; `curl localhost:11434/api/tags` |
| Reply "did nothing" | Digest older than 48 h, or message not from `TELEGRAM_CHAT_ID` | `jq 'select(.event|startswith("replies_"))' run.log` |

After any reboot: `systemctl is-active ollama`, `crontab -l`, then one manual
`python -m emailtriage.main`.
