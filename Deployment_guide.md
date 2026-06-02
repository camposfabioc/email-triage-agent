# EmailTriage — Deployment Guide (one-time runbook)

> Working file. Delete after the Pi is fully deployed and a real 07:00 digest has landed.

This guide walks through deploying EmailTriage to a Raspberry Pi 5 from scratch, in fine detail. It assumes **no prior Linux experience**. Every command is explained before you run it, and every expected output is shown so you know whether things worked.

## How to read this guide

- **Black box of text starting with `$`** or just plain text — that's a command to type or paste into a terminal. Don't type the `$` itself; it just marks "this is a shell prompt."
- **"on the dev PC"** = the computer you're sitting at right now (where the code lives).
- **"on the Pi"** = the Raspberry Pi, which you'll talk to over SSH (a way to control another computer's terminal remotely).
- Anything in `<angle brackets>` is a placeholder you must replace with a real value.
- Two terminal windows will be open most of the time: one logged into the Pi, one on the dev PC. The guide says **[DEV PC]** or **[PI]** at the top of each step so you know which window to use.

If you get stuck on a command, the troubleshooting tables at the end of each section cover the common cases.

---

## Starting state (where you are right now)

What's done:

- [x] Raspberry Pi 5, 8 GB RAM. **Not yet powered on.**
- [x] SD card already flashed with `rpi-imager` (Raspberry Pi OS **Lite**, 64-bit).
- [x] During imaging you set: hostname, username + password, SSH enabled, Wi-Fi (if not using Ethernet), locale, keyboard. (If you skipped any of these, you'll need to re-flash — see Appendix A.)
- [x] Telegram bot already created and `.env` already contains its token + chat id.
- [x] Gmail OAuth already done on the dev PC; `secrets/tokens/` contains one JSON file per account.

What's NOT done yet:

- [ ] Pi never booted.
- [ ] NVMe drive not yet available — we boot from SD.
- [ ] Nothing copied to the Pi.
- [ ] No cron yet.

---

## Step 0 — Pre-flight on the dev PC

**[DEV PC]**

Before powering the Pi on, make sure your secrets bundle is complete. If anything is missing, fix it here — the Pi cannot mint these from scratch because Raspberry Pi OS Lite has no web browser.

### 0.1 Open a terminal on the dev PC

On Ubuntu/Debian: press `Ctrl+Alt+T`, or search "Terminal" in the application menu.

You should see a prompt that looks something like `youruser@devpc:~$`. The `$` at the end is the shell prompt — you'll type commands after it.

### 0.2 Go to the project folder

Type this and press Enter:

```
cd ~/EmailTriage
```

`cd` means "change directory" — it's like double-clicking a folder.

Then type:

```
pwd
```

`pwd` means "print working directory" — it shows where you currently are. You should see:

```
~/EmailTriage
```

If you see something else, the path is different on your machine — figure out the right path before going further. (Use your file manager to find the EmailTriage folder, right-click → "Open in terminal" if available.)

### 0.3 Check the secrets bundle exists

Run:

```
ls -la .env credentials.json
```

`ls` is "list files." You should see two lines, one for `.env` and one for `credentials.json`. If either says `No such file or directory`, that file is missing and you must create it (refer to the Phase 0 and Phase 1 sections of `README.md`) before continuing.

Now list the Gmail tokens:

```
ls secrets/tokens/
```

You should see one `.json` file per Gmail account you configured (e.g. `personal.json`, `work.json`). The filenames must match what's in your `.env` under `GMAIL_ACCOUNTS`. To check that, run:

```
grep GMAIL_ACCOUNTS .env
```

You'll see a line like `GMAIL_ACCOUNTS=personal,work`. Every name in that comma-separated list must have a matching `<name>.json` file in `secrets/tokens/`. If something's missing, run `python scripts/gmail_auth.py` on the dev PC to fix it before moving on.

If you configured IMAP accounts (Yahoo, iCloud, …), check those too:

```
ls secrets/imap/ 2>/dev/null || echo "(no IMAP secrets — fine if IMAP_ACCOUNTS is empty)"
```

If you see filenames listed, good. If you see the "no IMAP secrets" message, that's also fine **as long as** `grep IMAP_ACCOUNTS .env` shows an empty value (`IMAP_ACCOUNTS=`).

### 0.4 Write down the Pi's hostname and username

When you flashed the SD card with rpi-imager, you typed a **username** (e.g. `youruser`) and a **hostname** (e.g. `raspberrypi`). You'll need both for SSH.

If you don't remember them:

1. Open rpi-imager on the dev PC.
2. Click the gear icon (Advanced options) — the username and hostname fields are still populated from your last session.
3. Write them down. Close rpi-imager without re-flashing.

For the rest of this guide, replace `<user>` with your username and `<host>` with `<hostname>.local` (the `.local` suffix is automatic local-network name resolution — it works on Linux and macOS out of the box).

> **Example:** if your username is `youruser` and hostname is `raspberrypi`, then:
> - `<user>` = `youruser`
> - `<host>` = `raspberrypi.local`
> - When the guide says `ssh <user>@<host>`, you'd actually type `ssh youruser@raspberrypi.local`.

Write both values down somewhere visible — you'll use them constantly.

---

## Step 1 — Boot the Pi for the first time

**[PI — physical actions]**

### 1.1 Insert the SD card

The SD card slot is on the underside of the Pi 5, opposite the USB-C power port. Push the card in (label-side facing the board) until it clicks.

### 1.2 Connect networking

Two options:

- **Ethernet (recommended for first boot):** plug an Ethernet cable from your router/switch into the Pi's Ethernet port. This avoids Wi-Fi troubleshooting on day one.
- **Wi-Fi:** rely on the credentials you typed into rpi-imager. If those were wrong, you can't fix them remotely — you'd have to re-flash.

### 1.3 Power on

Plug the USB-C power supply (official Pi 5 supply, 5V/5A recommended) into the Pi. The red power LED comes on solid; the green activity LED flickers.

### 1.4 Wait

**Wait 60–90 seconds.** On first boot, the Pi runs a setup script that expands the filesystem to fill the SD card, applies your imager settings, then reboots itself once. Don't rush this — disconnecting power during this window can corrupt the SD card.

The green activity LED settling into occasional blinks (not constant flashing) means the boot is done.

---

## Step 2 — Connect to the Pi over SSH

**[DEV PC]**

SSH ("Secure Shell") gives you a terminal on the Pi, controlled from the dev PC. Everything from now until the very end of the guide happens through SSH.

### 2.1 Try to connect

In your dev-PC terminal, type (replace placeholders):

```
ssh <user>@<host>
```

For example: `ssh youruser@raspberrypi.local`.

### 2.2 First-time prompts

**First prompt — host key fingerprint:**

```
The authenticity of host 'raspberrypi.local (...)' can't be established.
ED25519 key fingerprint is SHA256:....
Are you sure you want to continue connecting (yes/no/[fingerprint])?
```

Type `yes` and press Enter. (This warning is normal the first time you connect to any new machine.)

**Second prompt — password:**

```
<user>@<host>'s password:
```

Type the password you set in rpi-imager. **The cursor will not move while you type — that's normal**, the password is hidden. Press Enter when done.

### 2.3 You're in

You should now see a prompt like:

```
<user>@<hostname>:~ $
```

The hostname in the prompt is the Pi's name, not the dev PC's. You are now controlling the Pi.

> **Tip:** keep this Pi SSH window open. Open a **second** terminal on the dev PC for any future `scp` commands. We'll label each step's commands with **[PI]** (run in the SSH window) or **[DEV PC]** (run in the other window).

### 2.4 Sanity check — confirm you're on the Pi

**[PI]**

```
cat /etc/os-release
```

Look for these lines:
- `PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"`
- `ID=debian`

If you see those, you're on the right OS.

```
uname -m
```

Expect `aarch64` (64-bit ARM — the Pi 5's architecture).

```
df -h /
```

Expect a line showing `/dev/mmcblk0p2` (or similar `mmcblk` device) — this is the SD card. The "Avail" column should show several GB.

```
free -h
```

Expect "Mem:" total around `8.0Gi` — confirms you have the 8 GB Pi model.

### Troubleshooting Step 2

| Symptom | What it means | Fix |
|---|---|---|
| `ssh: Could not resolve hostname <host>` | `.local` mDNS isn't working on your network. | Find the Pi's IP via your router's admin page (look for the hostname or a new DHCP lease around boot time). Then `ssh <user>@<ip-address>`. Use that IP everywhere the guide says `<host>`. |
| `Connection refused` | Pi isn't up yet, or SSH wasn't enabled in rpi-imager. | Wait another minute. If still failing, you may have skipped enabling SSH at flash time — re-flash the card. |
| `Permission denied (password)` | Wrong username or wrong password. | Double-check the values you set in rpi-imager (gear icon → Advanced). |
| Stuck after typing password, no prompt | Slow first-boot SSH setup. | Wait 30 seconds. If still no prompt, hit `Ctrl+C` and re-try the `ssh` command. |

---

## Step 3 — Update the Pi's system software

**[PI]**

A fresh Pi OS install is often a few months behind on security patches. Update first.

### 3.1 Refresh the package index

```
sudo apt update
```

`sudo` runs the command as administrator — it'll ask for your password the first time. (Same password you used for SSH.) Cursor doesn't move while typing — that's normal.

`apt` is the package manager. `apt update` doesn't install anything yet — it just refreshes the list of what's available.

Wait for the prompt to come back (10–30 seconds). The last lines should mention how many packages can be upgraded.

### 3.2 Apply updates

```
sudo apt full-upgrade -y
```

`full-upgrade` installs all available updates. The `-y` means "answer yes to any confirmation prompts."

**This will take 5–15 minutes** on first run. Lots of text scrolls by — that's normal. Wait for the shell prompt to come back.

### 3.3 Reboot if the kernel was updated

If the upgrade installed a new kernel (you'll usually see `linux-image-*` in the upgrade list), reboot:

```
sudo reboot
```

The SSH connection will drop. **Wait 30–60 seconds**, then re-connect:

```
ssh <user>@<host>
```

(In your dev PC terminal — same command as Step 2.1. You may not be re-prompted for the host key this time.)

If the upgrade did not include a new kernel, no reboot needed.

### 3.4 Install the tools EmailTriage needs

```
sudo apt install -y python3 python3-venv git jq logrotate curl
```

This installs:
- `python3` and `python3-venv` — Python (already on the Pi; this confirms it).
- `git` — to clone the repo.
- `jq` — a JSON pretty-printer, useful for inspecting logs.
- `logrotate` — manages log file rotation so logs don't grow forever.
- `curl` — fetches files from URLs (needed by the Ollama installer).

Verify Python is at least 3.11:

```
python3 --version
```

Expect `Python 3.11.x` or higher. If lower, your Pi OS is older than expected — check that you flashed the latest Bookworm Lite image.

### 3.5 Set the timezone

```
sudo timedatectl set-timezone Europe/Amsterdam
```

Then:

```
timedatectl status
```

Look for:
- `Time zone: Europe/Amsterdam (CET, +0100)` or `(CEST, +0200)` depending on whether daylight saving is active.
- `Local time:` should match your wall clock (within a minute).
- `System clock synchronized: yes`.
- `NTP service: active`.

If `System clock synchronized: no`, wait a minute and re-check. If still `no`:

```
sudo systemctl restart systemd-timesyncd
```

Wait 10 seconds, then `timedatectl status` again.

---

## Step 4 — Install Ollama (the local LLM)

**[PI]**

Ollama is the local AI server that classifies your emails. It runs as a system service on the Pi.

### 4.1 Run the official installer

```
curl -fsSL https://ollama.com/install.sh | sh
```

Reading this command:
- `curl` downloads the installer script from ollama.com.
- `| sh` pipes the script straight into a shell to execute it.

**This will take 1–3 minutes.** It downloads Ollama (~500 MB), installs it, and registers a system service so it starts automatically on boot.

When done, the last lines should mention `Adding ollama user to render group...` or similar, ending at the shell prompt.

### 4.2 Make sure Ollama runs at boot and is running now

```
sudo systemctl enable --now ollama
```

This tells the system to start Ollama on every boot, and start it right now if it's not already.

Verify:

```
systemctl is-active ollama
```

Expect: `active`.

```
systemctl is-enabled ollama
```

Expect: `enabled`.

### 4.3 Download the model

```
ollama pull qwen2.5:3b
```

This downloads the AI model file (~2 GB). It'll show a progress bar.

**This will take 5–15 minutes** depending on your internet speed.

Verify the model is registered:

```
curl -s http://127.0.0.1:11434/api/tags
```

You'll see a JSON blob. Look for `"qwen2.5:3b"` somewhere inside. For a cleaner view:

```
curl -s http://127.0.0.1:11434/api/tags | jq '.models[].name'
```

Expect:

```
"qwen2.5:3b"
```

### 4.4 Smoke-test the model

```
curl -s http://127.0.0.1:11434/api/generate -d '{"model":"qwen2.5:3b","prompt":"ok?","stream":false}' | jq '.response, .done'
```

Expect a short text response (a sentence or two), then `true`. The first call takes 10–30 seconds while the model loads into RAM; subsequent calls are fast.

---

## Step 5 — Get the EmailTriage code onto the Pi

**[PI]**

### 5.1 Go to your home directory

```
cd ~
pwd
```

The `~` symbol means "my home folder." `pwd` should show `/home/<user>` (e.g. `/home/youruser`).

### 5.2 Clone the repo

```
git clone <YOUR REPO URL> EmailTriage
```

Replace `<YOUR REPO URL>` with your repository's URL — copy it from the green **Code** button on the repo's GitHub page (HTTPS is simplest). For a public repo the clone just works with no authentication. For a private fork, see "Private repo" below.

### Private repo (skip if your repo is public)

You'll need a deploy key. On the **Pi**:

```
ssh-keygen -t ed25519 -C "emailtriage-pi" -N "" -f ~/.ssh/id_ed25519
```

This creates an SSH key pair. Then:

```
cat ~/.ssh/id_ed25519.pub
```

Copy the entire output (starts with `ssh-ed25519`). On GitHub, go to your EmailTriage repo → Settings → Deploy keys → Add deploy key → paste it → save. Now retry the `git clone` command above.

### 5.3 Verify the clone

```
cd EmailTriage
ls
```

You should see `README.md`, `src/`, `scripts/`, `specs/`, `pyproject.toml`, `deploy/`, and others — the same files as on the dev PC.

```
git log --oneline -5
```

Shows the 5 most recent commits. Confirms you're on the right code version.

### 5.4 Create a Python virtual environment

A "virtual environment" (venv) is an isolated folder of Python packages, so this project's dependencies don't conflict with anything else on the system.

```
python3 -m venv .venv
```

This creates a `.venv/` folder inside `EmailTriage/`. Takes ~10 seconds.

### 5.5 Activate the venv and install dependencies

```
source .venv/bin/activate
```

Your prompt will change to start with `(.venv)` — that means the venv is active. Any `python` or `pip` commands now use the venv's isolated packages.

> **Important:** the venv is per-shell-session. If you disconnect SSH and reconnect, you'll need to `cd ~/EmailTriage && source .venv/bin/activate` again to re-enter it. (The cron wrapper does this automatically; you only need to do it for manual testing.)

Upgrade pip itself:

```
pip install --upgrade pip
```

Install the project and its dependencies (editable install — `-e .` reads `pyproject.toml`, installs the listed dependencies, and makes the `emailtriage` package importable):

```
pip install -e .
```

Takes 1–3 minutes. Long output is normal.

### 5.6 Smoke-test the install

```
python -c "import emailtriage.main, emailtriage.replies; print('ok')"
```

Expect output: `ok`. If you see `ModuleNotFoundError`, the install didn't complete — re-run `pip install -e .` and check for errors.

---

## Step 6 — Copy your secrets to the Pi

We can't store secrets in git, so they have to be transferred separately. We use `scp` ("secure copy") which goes over the same SSH connection.

### 6.1 Create the destination folders on the Pi

**[PI]**

```
mkdir -p ~/EmailTriage/secrets/tokens
mkdir -p ~/EmailTriage/secrets/imap
mkdir -p ~/EmailTriage/state
```

`-p` means "create parent folders as needed, don't error if it already exists." Nothing prints if it works.

### 6.2 Switch to your dev PC terminal

**[DEV PC]**

You should have a second terminal open (the one from Step 0). If you closed it, open a new one and:

```
cd ~/EmailTriage
```

### 6.3 Copy `.env`

Replace `<user>` and `<host>` with your actual values:

```
scp .env <user>@<host>:~/EmailTriage/.env
```

You'll be prompted for the Pi's password again. Type it (still hidden). You should see a one-line progress meter showing 100% transfer.

For example, with `<user>=youruser` and `<host>=raspberrypi.local`:

```
scp .env youruser@raspberrypi.local:~/EmailTriage/.env
```

### 6.4 Copy `credentials.json`

```
scp credentials.json <user>@<host>:~/EmailTriage/credentials.json
```

### 6.5 Copy the Gmail tokens

```
scp secrets/tokens/*.json <user>@<host>:~/EmailTriage/secrets/tokens/
```

The `*.json` means "every file ending in .json." Each file shows its own progress meter.

### 6.6 Copy IMAP secrets (only if you have any)

First check on the dev PC:

```
ls secrets/imap/
```

If you see filenames listed, copy them:

```
scp secrets/imap/*.json <user>@<host>:~/EmailTriage/secrets/imap/
```

If `ls` showed "No such file or directory" or nothing, **skip this step** — you don't have IMAP accounts.

### 6.7 Lock down permissions on the Pi

**[PI]** — switch back to your Pi SSH window.

```
cd ~/EmailTriage
chmod 600 .env credentials.json
```

`chmod 600` means "only the owner can read or write this file." Standard practice for secrets.

```
find secrets -type f -name "*.json" -exec chmod 600 {} +
```

This applies the same permission to every JSON file under `secrets/`.

Verify:

```
ls -la .env credentials.json
ls -la secrets/tokens/
```

Each file should show `-rw-------` at the start of its line (that's the visual representation of `600`).

### 6.8 Quick env sanity check

```
grep -E '^(GMAIL_ACCOUNTS|GMAIL_CREDENTIALS_PATH|GMAIL_TOKEN_DIR|OLLAMA_HOST|OLLAMA_MODEL|TELEGRAM_BOT_TOKEN|TELEGRAM_CHAT_ID)=' .env | awk -F= '{ if ($2 == "") print $1 " IS EMPTY"; else print $1 " ok" }'
```

Expect 7 lines, all ending in ` ok`. Any `IS EMPTY` line means that variable is blank in your `.env` and you must fill it in before continuing (use `nano .env` on the Pi to edit, save with `Ctrl+O` then `Ctrl+X`).

---

## Step 7 — First manual run from the Pi (THE moment of truth)

**[PI]**

This is the most important verification before automating anything. If this works, cron will work.

### 7.1 Make sure the venv is active

```
cd ~/EmailTriage
source .venv/bin/activate
```

Your prompt should start with `(.venv)`. If it already does, the second command is harmless.

### 7.2 Run the digest

```
python -m emailtriage.main
```

You'll see a stream of one-line JSON events scroll by. The whole run takes **30 seconds to 5 minutes** depending on how many unread emails you have (each one calls the LLM).

A **Telegram message** should land in your chat during or just after the run.

When the prompt returns, check the exit code:

```
echo $?
```

`echo $?` prints the exit code of the last command. Expect `0` (success). Other values: `1` = partial failure (some accounts worked, others didn't), `2` = config error.

### 7.3 If you want to inspect what happened

Re-run and save to a file:

```
python -m emailtriage.main 2>&1 | tee /tmp/run.jsonl
```

Then make it readable:

```
jq -r '"\(.event)\t\(.run_id // "-")"' /tmp/run.jsonl
```

The sequence should be: `run_started` → `accounts_loaded` → `account_fetch_ok` (per account) → `account_classify_ok` (per account) → `digest_built` → `digest_sent` → `run_finished`.

### 7.4 Also smoke the reply handler

```
python -m emailtriage.replies
echo $?
```

Expect exit `0`. The output will be one or two JSON events, ending in `replies_run_finished`. On first run it'll say `no_digest_state` (if you haven't yet had a digest) or `no_updates` (if you have but nobody's replied yet).

### Troubleshooting Step 7

| Symptom | Cause | Fix |
|---|---|---|
| `Configuration error: ...` printed to red, exit 2 | A required env var is missing or `GMAIL_ACCOUNTS` is empty/malformed. | `nano .env`, fix it, save, retry. |
| `account_fetch_failed` for every account | OAuth tokens are wrong scope or expired. | On the dev PC: `cd ~/EmailTriage && rm secrets/tokens/*.json && python scripts/gmail_auth.py`. Then re-do Step 6.5. |
| `account_classify_failed` everywhere with "connection refused" | Ollama service not running. | `sudo systemctl restart ollama`, wait 5 seconds, retry. |
| `digest_send_failed` | Wrong Telegram bot token or chat id. | Verify on the dev PC by running `python scripts/telegram_smoketest.py`. Fix `.env` (Pi side), retry. |
| Telegram message arrives but shows `<b>` tags literally | (Shouldn't happen — Phase 4 uses HTML mode.) | Re-run `pip install -e .` to make sure versions match. |
| Run hangs at "account_classify_ok" for one account, takes forever | First LLM call is slow (model loading). | Wait — first run can be 5+ min. Subsequent runs are faster. |

**Do not move on until Step 7 succeeds with exit code 0.** Cron will not magically fix a broken manual run.

---

## Step 8 — Install the cron schedule

**[PI]**

Cron is the Linux job scheduler. We're adding two recurring jobs: the daily digest at 07:00, and the reply handler every 5 minutes during waking hours.

### 8.1 Find your username and home path

```
whoami
```

Note the output (e.g. `youruser`). You'll need it.

```
echo $HOME
```

Note the output (e.g. `/home/youruser`).

### 8.2 Confirm the wrapper scripts exist and are executable

```
ls -la ~/EmailTriage/scripts/run_cron.sh ~/EmailTriage/scripts/run_replies.sh
```

Both lines should start with `-rwxr-xr-x` (the `x` letters indicate executable permission). If they don't:

```
chmod +x ~/EmailTriage/scripts/run_cron.sh ~/EmailTriage/scripts/run_replies.sh
```

### 8.3 Open your crontab

```
crontab -e
```

**First-time prompt — choose an editor:**

```
Select an editor.  To change later, run 'select-editor'.
  1. /bin/nano        <---- easiest
  2. /usr/bin/vim.basic
  3. /usr/bin/vim.tiny
Choose 1-3 [1]:
```

Press `1` and Enter (or just Enter to take the default). Nano is the friendliest editor.

### 8.4 Add the two production lines

You're now in the nano editor. The file already has a bunch of commented lines (lines starting with `#`) explaining cron syntax. Scroll to the **very bottom** of the file using the arrow keys.

Type these two lines, replacing `<user>` with your actual username from Step 8.1:

```
0 7 * * *       /home/<user>/EmailTriage/scripts/run_cron.sh
*/5 7-22 * * *  /home/<user>/EmailTriage/scripts/run_replies.sh
```

For example, if your username is `youruser`:

```
0 7 * * *       /home/youruser/EmailTriage/scripts/run_cron.sh
*/5 7-22 * * *  /home/youruser/EmailTriage/scripts/run_replies.sh
```

What the cron syntax means:
- `0 7 * * *` = "at minute 0 of hour 7, every day, every month, every weekday" → 07:00 daily.
- `*/5 7-22 * * *` = "at minutes 0,5,10,…,55 of hours 7–22, every day" → every 5 min between 7am and 10pm.

### 8.5 Save and exit nano

Press `Ctrl+O` (write out), then Enter (confirm filename), then `Ctrl+X` (exit).

You should see a message like `crontab: installing new crontab` back at the shell prompt.

### 8.6 Verify the crontab is installed

```
crontab -l
```

This prints your current crontab. You should see the two lines you added at the bottom. Anything else is just the default comments — that's fine.

### 8.7 Verify the cron daemon is running

```
systemctl is-active cron
```

Expect: `active`. If you see `inactive` or `failed`:

```
sudo systemctl enable --now cron
```

---

## Step 9 — Verify cron actually works (with a temporary every-minute test)

**[PI]**

We can't wait until 07:00 tomorrow to find out the cron path is broken. So we add a third, **temporary** entry that runs every minute, watch it fire once, then remove it.

> **CRITICAL:** if you skip the removal step at the end of this section, the digest will send every minute forever. Read all of Step 9 before starting.

### 9.1 Add a temporary test entry

```
crontab -e
```

Add ONE more line, **above** or **below** the two existing entries (order doesn't matter), again replacing `<user>`:

```
* * * * *       /home/<user>/EmailTriage/scripts/run_cron.sh
```

`* * * * *` = "every minute of every hour."

Save with `Ctrl+O`, Enter, `Ctrl+X`.

### 9.2 Watch the log file

```
tail -F ~/.local/state/emailtriage/run.log
```

`tail -F` keeps the file open and shows new lines as they're appended. If the file doesn't exist yet, `tail` will wait for it (the wrapper creates it on first run).

**Wait up to 90 seconds.** A burst of JSON-lines will appear, ending with a `run_finished` event. A digest also lands in your Telegram chat.

Press `Ctrl+C` to stop the tail (this only stops watching the file; the log keeps being written).

### 9.3 Spot-check the events

```
jq -r '"\(.event)\t\(.run_id // "-")"' ~/.local/state/emailtriage/run.log | tail -20
```

You should see the same kind of sequence as in Step 7.3, ending in `run_finished`.

### 9.4 REMOVE THE TEMPORARY ENTRY — do not skip this

```
crontab -e
```

Find the `* * * * *` line you added in Step 9.1 and delete it (use the arrow keys to position the cursor, then `Ctrl+K` in nano cuts the whole line).

Save with `Ctrl+O`, Enter, `Ctrl+X`.

Verify:

```
crontab -l
```

You should see **exactly two** non-comment lines:
- `0 7 * * *       /home/<user>/EmailTriage/scripts/run_cron.sh`
- `*/5 7-22 * * *  /home/<user>/EmailTriage/scripts/run_replies.sh`

If you see three lines, repeat Step 9.4.

### 9.5 Confirm no more digest spam

```
date
```

Note the time printed.

```
sleep 90
```

This pauses 90 seconds. Then:

```
jq -r 'select(.event == "run_started") | .ts' ~/.local/state/emailtriage/run.log | tail -3
```

The latest timestamp should be from **before** the `date` you noted, not after. (If it's after, the temporary entry is still in — repeat Step 9.4.)

---

## Step 10 — Install log rotation

**[PI]**

The log file will grow over time. Logrotate compresses and ages out old logs daily.

### 10.1 Copy the template into the system config

```
cd ~/EmailTriage
sudo cp deploy/logrotate.emailtriage /etc/logrotate.d/emailtriage
```

### 10.2 Substitute the placeholders

The template has `__LOG_PATH__` and `__USER__` placeholders. Replace them with real values:

```
sudo sed -i "s|__LOG_PATH__|$HOME/.local/state/emailtriage/run.log|; s|__USER__|$(whoami)|g" /etc/logrotate.d/emailtriage
```

What this does: `sed -i` edits the file in place. The two `s|...|...|` substitutions replace the placeholders with `$HOME` (your home dir) and `$(whoami)` (your username).

Verify:

```
cat /etc/logrotate.d/emailtriage
```

You should see the real paths and username, with no `__PLACEHOLDER__` text remaining.

### 10.3 Dry-run to confirm it parses

```
sudo logrotate -d /etc/logrotate.d/emailtriage
```

`-d` means "dry run, don't actually rotate." Lots of debug output scrolls by. Look near the end for:

- `Handling 1 logs` — good.
- **No** lines starting with `error:` — good.

If you see `error: skipping "..." because parent directory has insecure permissions`:

```
chmod 750 ~/.local/state/emailtriage
```

Then re-run the dry-run.

### 10.4 Force a rotation now (optional, reassuring)

```
sudo logrotate -f /etc/logrotate.d/emailtriage
ls -la ~/.local/state/emailtriage/
```

You should see two files: `run.log` (likely small after `copytruncate`) and `run.log.1` (the rotated copy of what was there before).

From now on, this rotation happens automatically every day via `/etc/cron.daily/logrotate`.

---

## Step 11 — Verify the reply path end-to-end

**[Telegram + PI]**

If it's currently between 07:00 and 22:00 local time, the reply handler is already running every 5 min on its own.

### 11.1 Reply to the digest message in Telegram

In your Telegram app, find the most recent digest message from the bot and reply to it (long-press → Reply on mobile; right-click → Reply on desktop) with:

```
marcar #1 como lido
```

(This means "mark #1 as read" in Portuguese — the system was built around pt-BR.)

### 11.2 Wait for the acknowledgement

Within **up to 5 minutes**, the bot replies with something like:

```
✅ 1 marcado como lido (#1)
```

If you don't want to wait, **[PI]** trigger a tick manually:

```
cd ~/EmailTriage
source .venv/bin/activate
python -m emailtriage.replies
```

### 11.3 Verify the action took effect

Open the actual Gmail mailbox (in your normal email app or browser). The email referenced by `#1` should no longer be marked unread.

### 11.4 Inspect the logs

**[PI]**

```
jq -r 'select(.event | startswith("replies_") or startswith("ack_") or startswith("action_")) | "\(.event)\t\(.run_id // "-")"' ~/.local/state/emailtriage/run.log | tail -10
```

Expect a sequence ending with `replies_run_finished`.

---

## Step 12 — Wait for the real 07:00 production run

There's nothing more to do tonight. Tomorrow morning:

1. At ~07:00 Europe/Amsterdam, a digest should arrive in your Telegram chat automatically.
2. **[PI]** confirm:

```
jq -r 'select(.event == "run_finished") | "\(.ts)\texit=\(.exit_code)\tclassified=\(.classified_total)"' ~/.local/state/emailtriage/run.log | tail -5
```

You should see a recent line with `exit=0`.

3. If the digest didn't arrive, walk the log forward from the morning's `run_started` event to find where it stopped.

---

## Step 13 — When the deployment is complete

Once you have:

- [ ] At least one real 07:00 digest delivered automatically via cron.
- [ ] At least one successful Telegram reply round-trip.
- [ ] Logrotate config installed and dry-run-clean.

You can delete this guide from the dev PC (it's not under git, so just removing the file is enough):

**[DEV PC]**

```
cd ~/EmailTriage
rm Deployment_guide.md
```

The README has the durable version of everything in this file.

---

## Appendices

### Appendix A — I missed an rpi-imager setting; do I need to re-flash?

| Missing setting | Severity | Workaround |
|---|---|---|
| SSH not enabled | Blocker | Re-flash. There's no way to enable SSH on a headless Pi without a console. |
| Wrong Wi-Fi password | Blocker (if no Ethernet) | Re-flash, or use Ethernet for first boot then run `sudo raspi-config` → Network. |
| Wrong hostname | Cosmetic | Once SSH'd in: `sudo hostnamectl set-hostname <newname>`, then reboot. |
| Wrong locale / keyboard | Cosmetic | `sudo raspi-config` → Localisation. |

To re-flash: open rpi-imager again, pick the OS, click the gear icon and fix the setting, write to the same SD card (it'll wipe and re-write).

### Appendix B — Pi doesn't show up on the network

1. **Check the LEDs.** Red power LED solid = power OK. Green activity LED blinking = SD card being read. Both dark = power issue.
2. **Try Ethernet.** Plug an Ethernet cable from the Pi to your router. Most network issues are Wi-Fi credential problems.
3. **Check your router's DHCP table.** Most routers have an admin page (often `http://192.168.1.1` or `http://192.168.0.1`) listing connected devices. Look for a fresh entry around the time the Pi booted.
4. **Plug in HDMI + USB keyboard.** Worst case: connect the Pi to a monitor + keyboard, log in directly, run `ip addr` to see its IP, then `sudo systemctl status ssh` to confirm SSH is up.

### Appendix C — Ollama is slow or model won't load

- First call after a fresh boot or long idle takes 10–30 seconds while the 2 GB model maps into RAM. **This is normal.**
- Subsequent calls within a few minutes are fast (model stays warm).
- If `ollama pull` keeps stalling: `sudo systemctl restart ollama`, then retry.
- Out of memory? `free -h` — if `available` is less than 3 GB, something else is hogging memory. On a fresh Lite install this shouldn't happen.

### Appendix D — Forgot the Pi password

If you can no longer log in: the only realistic fix is to mount the SD card on another Linux machine and edit `/etc/shadow`, or re-flash. Don't let this happen — write the password down somewhere.

### Appendix E — How to safely reboot the Pi

```
sudo reboot
```

The SSH connection drops. Wait 30–60 seconds, then reconnect with the same `ssh <user>@<host>` command.

### Appendix F — How to safely shut down the Pi

Always shut down cleanly before pulling power:

```
sudo shutdown -h now
```

Wait until the green activity LED stops flickering (~10 seconds). Then unplug.

### Appendix G — Reboot / power-loss behaviour

If the Pi is off when 07:00 fires, that morning's digest is **silently missed**. There is no catch-up by design. Silence in the chat is the alert. Post-reboot health-check:

**[PI]**

```
systemctl is-active ollama
crontab -l
cd ~/EmailTriage && source .venv/bin/activate
python -m emailtriage.main
```

If all four show healthy output and `python -m emailtriage.main` exits 0 with a digest in Telegram, you're good — the next 07:00 cron will fire normally.

### Appendix H — NVMe migration (do this when the drive arrives)

Cross-reference: README "Storage migration (SD → NVMe)" section. Short version, **[PI]**:

```
sudo apt install -y rpi-clone
lsblk
sudo rpi-clone nvme0n1
sudo raspi-config
```

In `raspi-config` GUI: Advanced Options → Boot Order → "NVMe/USB Boot". Then:

```
sudo shutdown -h now
```

Remove SD card, power on, SSH back in:

```
findmnt /
```

Should show `/dev/nvme0n1p2` (or similar). Everything app-side migrates with `rpi-clone` because it all lives under `$HOME`.

### Appendix I — Updating the code later

**[PI]**

```
cd ~/EmailTriage
git pull
source .venv/bin/activate
pip install -e .
```

To roll back to a previous version:

```
git log --oneline -10
git reset --hard <commit-from-the-list>
```
