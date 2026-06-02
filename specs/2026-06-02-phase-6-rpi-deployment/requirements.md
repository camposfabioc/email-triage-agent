# Phase 6 — Scheduling & RPi deployment: Requirements

## Context
Final slice of work toward the MVP described in [../mission.md](../mission.md). All upstream phases have shipped: Phase 1 (Gmail multi-account fetch), Phase 1.5 (IMAP fetch), Phase 2 (LLM classification), Phase 3 (digest formatting), Phase 4 (Telegram delivery), Phase 5 (end-to-end orchestration), Phase 5.5 (interactive Telegram replies).

Phase 6 moves the code from the dev PC onto the production Raspberry Pi 5 (8 GB, **booting from SD card today; NVMe migration documented for when the drive arrives**) and lets it run unattended on cron. No new application code. The deliverables are: a deployed checkout on the Pi, a working Ollama service, two cron entries (daily digest at 07:00 and a reply-handler tick every 5 min between 07:00–22:00), a log file with daily rotation, a README "Deployment" section that someone could follow from a blank Pi, a documented SD→NVMe migration path, and a documented reboot/power-loss behavior section.

The Pi is physically available and ready (running **Raspberry Pi OS Lite, 64-bit** — headless, no GUI). Phase 6 ends with a real digest landing in the configured Telegram chat at 07:00 from the Pi, and a reply to that digest being acted upon within ≤ 5 min by the on-Pi reply handler.

## Scope

### In scope

**Pi provisioning**
- **Raspberry Pi OS Lite (64-bit, Debian 12 / bookworm)** — headless, no desktop, SSH enabled at flash time via `rpi-imager`'s advanced options. Fully updated (`apt update && apt full-upgrade`).
- **Storage today: SD card.** NVMe drive is not yet available; the README documents the SD→NVMe migration as a separate step to run when the drive arrives (`rpi-clone`-based, see "Storage migration" below).
- System timezone set to **`Europe/Amsterdam`** (`sudo timedatectl set-timezone Europe/Amsterdam`). The cron `0 7 * * *` line is interpreted in system local time; the owner is on CEST/CET. DST transitions are handled by the OS — cron will continue to fire at 07:00 local time across the spring/autumn changes.
- Python 3.11+ available as `python3` (bookworm ships 3.11). `python3-venv`, `git`, `jq`, `logrotate`, `curl`, `rpi-clone` installed via `apt`.
- A dedicated, non-root user owns the checkout, venv, secrets, logs, and cron entries. Default: the existing login user (no new user created unless one is missing).
- **Lite-specific implications baked into the runbook:**
  - No GUI / no browser on the Pi → OAuth flows (Gmail `gmail_auth.py`) cannot run on the Pi. Tokens are minted on the dev PC and scp'd over, exactly as the secrets-transfer step already requires.
  - All install/verify steps in the README are CLI-only: `apt`, `curl`, `crontab -e`, `jq`, no `raspi-config` GUI assumptions.
  - First boot: enable SSH via the imager's advanced options (or by dropping an empty `ssh` file on the boot partition). README spells this out so a Lite first-time user isn't stuck on a black screen.

**Storage migration (SD → NVMe)**
- Documented as a dedicated README subsection, executed only when the NVMe drive arrives. Not part of the initial deployment.
- Approach: `rpi-clone` CLI walkthrough (Lite-friendly, no GUI required):
  1. Physically install the NVMe HAT + drive.
  2. `sudo apt install rpi-clone`.
  3. Confirm the drive shows up: `lsblk` shows `nvme0n1`.
  4. `sudo rpi-clone nvme0n1` — clones running SD root onto NVMe (interactive prompts).
  5. Adjust boot order via `sudo raspi-config` → Advanced → Boot Order → "NVMe/USB Boot" (or equivalently `sudo rpi-eeprom-config --edit` and set `BOOT_ORDER=0xf416`).
  6. `sudo shutdown -h now`, remove SD card, power on.
  7. Verify boot from NVMe: `findmnt /` shows `/dev/nvme0n1p2` (or similar).
  8. Re-run `bash scripts/ollama_smoketest.sh` and `python -m emailtriage.main` to confirm nothing regressed.
- All app paths (`~/EmailTriage`, `~/.local/state/emailtriage/run.log`, secrets) live under `$HOME`, which `rpi-clone` carries over — no path changes after migration.
- The cron entries continue to work unchanged (paths reference `$HOME` indirectly via the wrapper's `cd`).

**Reboot / power-loss behavior**
- Documented as a dedicated README subsection. The system follows a "no catch-up" policy by design:
  - If the Pi is powered off when 07:00 fires, that day's digest is **silently missed**. There is no `@reboot` recovery or anacron catch-up.
  - The mission's empty-day heartbeat ([../mission.md](../mission.md)) makes silence in the chat at 07:00 the alert signal — "no digest" means either zero emails (covered by the heartbeat) or something is wrong with the run (cron, Pi, network).
  - On reboot, the following recover automatically with no operator action:
    - `ollama.service` (systemd `enable --now` during provisioning).
    - Cron daemon (systemd default).
    - User crontab (persists across reboots; lives in `/var/spool/cron/crontabs/<user>`).
    - `.env`, venv, secrets (filesystem, survive reboot trivially).
  - Phase 5.5 state (`state/last_digest.json`, Telegram offset) survives reboot — it's an on-disk file. The 48 h staleness guard means a Pi off for more than two days won't act on stale digest references when it comes back.
  - In-flight runs are not resumed. If `python -m emailtriage.main` was running when the Pi lost power, the partial run is lost; the next 07:00 cron will start fresh.
  - Operator recovery checklist (in README): after a reboot, `systemctl is-active ollama`, `crontab -l`, and one manual `python -m emailtriage.main` are enough to confirm the system is healthy without waiting for the next 07:00.

**Ollama on-device**
- Official installer: `curl -fsSL https://ollama.com/install.sh | sh` — registers `ollama.service` under systemd, listening on `127.0.0.1:11434`.
- `sudo systemctl enable --now ollama` so it survives reboots.
- `ollama pull qwen2.5:3b` (the production model from [../tech-stack.md](../tech-stack.md)).
- Smoke-test from the Pi: `bash scripts/ollama_smoketest.sh` returns a JSON with `"done":true`.

**Repo deployment**
- Method: **`git clone` + `git pull`**. The Pi has its own checkout under `~/EmailTriage` (path documented in README; not hardcoded anywhere in the repo). Future updates are `git pull && pip install -r requirements.txt`.
- Venv at `~/EmailTriage/.venv` created with `python3 -m venv .venv` + `pip install -r requirements.txt`.
- Secrets transferred **out-of-band via `scp`**, never via git:
  - `.env` (Telegram + Ollama + Gmail/IMAP env vars)
  - `credentials.json` (Gmail OAuth client, shared across accounts)
  - `secrets/tokens/*.json` (per-Gmail-account OAuth tokens — minted with `gmail.modify` scope per Phase 5.5)
  - `secrets/imap/*.json` (per-IMAP-account app passwords)
- All secret paths are already gitignored. README lists the full file inventory.

**Cron wrappers**
- `scripts/run_cron.sh` (already exists, fleshed out in Phase 6):
  - `set -euo pipefail`
  - `cd` to repo root (resolved from the script's own location)
  - Activate `.venv`
  - Export `.env` into the environment (`set -a; . ./.env; set +a` — cron's env is empty)
  - `exec python -m emailtriage.main >> "$LOG" 2>&1`
  - `$LOG` defaults to `~/.local/state/emailtriage/run.log`; overridable via `EMAILTRIAGE_LOG`.
  - Pre-flight `mkdir -p "$(dirname "$LOG")"` so the first run on a fresh Pi doesn't fail on a missing dir.
- `scripts/run_replies.sh` — new file, same shape as `run_cron.sh` but `exec python -m emailtriage.replies`. Same log file (`run.log`) by default, so a single tail/jq covers both flows; events already namespace themselves (`run_started` vs `replies_run_started`).

**Cron entries**
On the Pi, in the deploy user's crontab (`crontab -e`):
```
0 7 * * *       /home/<user>/EmailTriage/scripts/run_cron.sh
*/5 7-22 * * *  /home/<user>/EmailTriage/scripts/run_replies.sh
```
README documents both lines and the one-off `* * * * *` test entry used during verification (and the explicit revert step).

**Log rotation**
- Log file: `~/.local/state/emailtriage/run.log` (per [../tech-stack.md](../tech-stack.md)).
- Logrotate config shipped at `deploy/logrotate.emailtriage` — installed by the operator into `/etc/logrotate.d/emailtriage` with the user/path substituted (README spells out the two lines to edit). User-mode logrotate via cron is also viable but harder to debug; system logrotate is the default.
- Rotation policy: daily, keep 14 days, compress, `notifempty`, `copytruncate` (avoids signaling the long-lived process — though cron jobs are short-lived, `copytruncate` is the safe default for shared logs that may have a tail open).

**README "Deployment" section**
End-to-end runbook covering: hardware/OS assumptions (Pi OS Lite, SD boot today), first-boot SSH enablement, apt prerequisites, Ollama install + model pull, repo clone, venv, secrets transfer checklist (with `scp` commands — the only path on a headless Pi without a browser), env var sanity check, manual `python -m emailtriage.main` dry run from the Pi, cron entries (digest + replies), logrotate install, one-off `* * * * *` verification then revert, an "updating later" section (`git pull && pip install -r requirements.txt`), a **"Storage migration (SD → NVMe)"** subsection for when the drive arrives, and a **"Reboot / power-loss behavior"** subsection documenting the no-catch-up policy and the recovery checklist.

### Out of scope (later phases / explicitly deferred)
- New application code, refactors, or test changes. Phase 6 is deployment only.
- Token-refresh edge cases when a Gmail refresh token is revoked (Phase 7).
- Alternative models / accuracy tuning (Phase 7).
- Persisting run history to SQLite (Phase 7).
- Sender-domain heuristic pre-filter (Phase 7).
- External health-check / heartbeat monitoring (e.g. healthchecks.io). The Phase 5 empty-day heartbeat — a daily Telegram message even on zero emails — is the liveness signal per [../mission.md](../mission.md).
- Ansible / Nix / any provisioning automation. The README runbook is the authoritative install path; one Pi, one owner.
- Multi-Pi or HA. Single device.
- Automatic catch-up of missed runs after a reboot or power loss. Behavior is documented (see "Reboot / power-loss behavior" above) but no `@reboot` entry or anacron is installed — silence in the chat is the intended signal that something is off.

## Key decisions

- **Cron over systemd timers.** Per [../tech-stack.md](../tech-stack.md): a single daily job and a 5-minute reply tick don't justify systemd units. `crontab -e` is one command, the entries are two lines, and `grep CRON /var/log/syslog` is sufficient observability. Adopting systemd timers would mean shipping two unit files plus two timer files for no operational gain on a single-user Pi.

- **User crontab, not `/etc/cron.d`.** Job runs as the deploy user, not root. Secrets in `.env` and `secrets/` stay readable only by that user; no privilege escalation needed. `crontab -e` survives `apt full-upgrade` cleanly; `/etc/cron.d` files can get touched by package updates.

- **Wrapper script over `0 7 * * * cd /path && . .venv/bin/activate && python -m ...`.** Cron's env is empty, error handling in a one-liner is impossible, and any future tweak (different log path, extra pre-flight, etc.) means re-editing the crontab. A wrapper concentrates all run-time concerns (cwd, venv, env export, log redirect) into a checked-in script the rest of the team can review and `set -euo pipefail`.

- **Same log file for digest and replies.** Both modules emit JSON-lines with distinct `event` prefixes (`run_started` / `digest_sent` vs `replies_run_started` / `ack_sent`) and their own `run_id`. Mixing into one file means a single `tail -f` and a single `jq` filter give a complete operational view. Splitting (`run.log` / `replies.log`) would double the rotation config and the debugging surface for no real benefit.

- **`~/.local/state/emailtriage/run.log` (XDG) over `/var/log/emailtriage/`.** A non-root user can't write `/var/log/` without sudo. XDG state dir is the standard "long-lived per-user state" location, gets created lazily by the wrapper, and survives package updates.

- **System logrotate over per-user.** System logrotate runs daily via `/etc/cron.daily/logrotate`, is well-understood, and lets `copytruncate` work without the user having to maintain their own rotation cron. Cost is one operator step at install time; tradeoff is acceptable for a single-Pi deployment.

- **`copytruncate` rotation, not signal-based.** The digest process is short-lived (seconds), so HUPing isn't needed; the reply process likewise. `copytruncate` is the safe default — if rotation happens to overlap with a running tick, the worst case is a few duplicated bytes at the rotation boundary. No log lines lost.

- **Timezone `Europe/Amsterdam` on the Pi.** The owner is in the Netherlands (CET/CEST). Cron's `0 7 * * *` is interpreted in system local time, so the timezone needs to be explicit. Setting via `timedatectl` survives reboots and DST transitions — cron continues to fire at 07:00 local across the spring-forward / fall-back changes without code or config edits. (Summaries are still emitted in pt-BR per the Phase 2 prompt; that's a language choice, not a timezone choice.)

- **Raspberry Pi OS Lite.** Headless, no desktop. The Pi is a deployment target, not a development machine — there's nothing to do on it that needs a GUI. Lite gives more free RAM for Ollama (`qwen2.5:3b` plus the digest run fit comfortably in 8 GB only because Lite isn't holding ~500 MB for a desktop session) and a smaller surface area to maintain. Browser-required steps (OAuth) already happen on the dev PC; Lite just confirms that constraint.

- **SD boot today, NVMe later.** The Pi 5 boots happily from SD for the workload (the daily run is bursty CPU + a few MB of I/O — SD latency is not the bottleneck). Once the NVMe drive arrives, the README's `rpi-clone` walkthrough migrates the running system in place — no reinstall, no reconfiguration. Until then, SD is fine. The model file (~2 GB) lives under `~/.ollama/`, which migrates with the rest of `$HOME`.

- **No catch-up after a missed run.** If the Pi is off at 07:00, that day's digest is silently missed; the next morning resumes normally. Adopting `@reboot` or anacron would add a moving part (a "did today's run already happen?" marker) and a second class of run (delayed catch-up) that the rest of the system doesn't model. Silence at 07:00 *is* the alert — the daily heartbeat exists precisely so the owner notices a missing digest. If two consecutive silent mornings ever become a real operational pain, Phase 7 can revisit; not preemptively.

- **Ollama from the official installer.** The shell installer sets up the systemd service, places the binary, and configures the default models dir. Manual installation would require us to write our own unit file; for one device this is gratuitous. The installer is idempotent (re-running it upgrades in place), so updates later are one command.

- **`git pull` over `rsync`.** Pinning to a known commit on the Pi makes rollbacks trivial (`git reset --hard <prev>`), keeps the dev PC and the Pi looking at the same code, and matches the rest of the repo's git-native workflow. Secrets stay out of git regardless — they're scp'd once and survive `git pull`.

- **Secrets transferred out of band, not generated on the Pi.** OAuth tokens are minted on a machine with a browser (the dev PC) because the OAuth flow requires one. IMAP app passwords are generated in each provider's web UI. Re-running `gmail_auth.py` on the Pi would require a desktop browser, which the headless Pi typically doesn't have. Once-per-account `scp` is the path of least friction.

- **One-off `* * * * *` test entry, then revert.** Roadmap explicitly calls for this — it's the only way to verify the cron environment, wrapper, env-export, and log path end-to-end without waiting for 07:00. README documents both the install and the revert as two separate steps so the verification window is bounded.

- **No external monitoring (yet).** Mission says "Fail loud: if classification or delivery fails, the owner is notified rather than the run silently skipped." Phase 5's top-level alert covers in-run failures. The remaining failure mode is "cron didn't fire / Pi is off" — for which the daily heartbeat is the canary. If silence for one morning ever proves insufficient (i.e. the owner sleeps in past 07:00 and doesn't notice), Phase 7 can add healthchecks.io. Not preemptively.

## Environment / config
- No new env vars in Phase 6. Existing ones from Phase 1/2/4/5.5 carry over:
  - `GMAIL_CREDENTIALS_PATH`, `GMAIL_ACCOUNTS`, `GMAIL_TOKEN_DIR`
  - `IMAP_ACCOUNTS`, `IMAP_SECRETS_DIR`
  - `OLLAMA_BASE_URL` (defaults to `http://127.0.0.1:11434` — correct on-Pi), `OLLAMA_MODEL`
  - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
- Optional new wrapper-level env vars (documented, not required):
  - `EMAILTRIAGE_LOG` — overrides the default `~/.local/state/emailtriage/run.log` path. Useful for the verification phase.

## Dependencies
- No new Python dependencies.
- System packages on the Pi: `python3`, `python3-venv`, `git`, `jq`, `logrotate`, `curl`, `rpi-clone` (the last one only needed at NVMe-migration time). All from `apt` on bookworm.
- Ollama via its official installer.

## Files added / changed
- `scripts/run_cron.sh` — fleshed out from the Phase 0 stub: env export, log path with default, `mkdir -p` for the log dir.
- `scripts/run_replies.sh` — new, same shape as `run_cron.sh` but invokes `emailtriage.replies`.
- `deploy/logrotate.emailtriage` — new, shipped logrotate config (operator copies + edits paths).
- `README.md` — new "Deployment" section.
- `specs/roadmap.md` — refresh Phase 6 bullets to reflect what actually shipped (run_replies wrapper, logrotate config path, timezone step).

## References
- Mission and principles (always-on Pi, fail loud, single owner): [../mission.md](../mission.md)
- Hardware/OS, scheduling, logging targets: [../tech-stack.md](../tech-stack.md)
- Phase ordering and Phase 6 bullets: [../roadmap.md](../roadmap.md)
- Phase 5 (entry point `python -m emailtriage.main`, exit codes, log shape): [../2026-05-29-phase-5-orchestration/](../2026-05-29-phase-5-orchestration/)
- Phase 5.5 (reply handler, `gmail.modify` scope rotation, `*/5` cron cadence): roadmap §"Phase 5.5"
