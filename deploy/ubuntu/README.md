# Deploying to an Ubuntu server on the LAN

Target: Ubuntu Server 22.04 or newer (for example `pkn-server`), reachable from the office network over plain HTTP. The installer sets up PostgreSQL, the API (gunicorn under systemd), nginx, a restricted database role and a nightly backup.

## 1. Build the package (on the Windows PC)

```powershell
cd frontend; npm run build; cd ..
powershell -ExecutionPolicy Bypass -File scripts\build_ubuntu_package.ps1
```

This writes `deploy\out\kpa-deploy.tar.gz`.

## 2. Copy it to the server

```powershell
scp deploy\out\kpa-deploy.tar.gz <user>@pkn-server:~
```

## 3. Install (on the server)

```bash
tar -xzf kpa-deploy.tar.gz
sudo bash kpa-deploy/install.sh
```

The server needs internet access during installation (Ubuntu packages and Python libraries). When it finishes, the installer prints the addresses to open, for example `http://pkn-server`.

The first administrator's sign-in details are saved on the server:

```bash
sudo cat /root/kpa-credentials.txt
```

Sign in, change the password from the account menu, then delete that file.

## Updating later

Build a new package, copy it and run `sudo bash kpa-deploy/install.sh` again. Existing data, passwords and secrets are kept; new database migrations are applied.

## Updating pkn-server through Remote Desktop

pkn-server has no SSH key or file share from the Windows PC. Copy the package as text through the Remote Desktop clipboard:

1. On the PC, put the package on the clipboard as base64:
   ```powershell
   $b = [Convert]::ToBase64String([IO.File]::ReadAllBytes("deploy\out\kpa-deploy.tar.gz"), 'InsertLineBreaks')
   Set-Clipboard -Value (($b -replace "`r`n","`n") + "`n")
   (Get-FileHash deploy\out\kpa-deploy.tar.gz -Algorithm SHA256).Hash.ToLower()
   ```
2. In the server's Terminal, run `cat > ~/kpa.b64` and press Enter. Paste with **Ctrl+Shift+V** and wait until the paste ends, then press **Ctrl+D**. Do not paste the text straight at the prompt: about 870 KB on one input line stalls the shell.
3. Decode, check and install:
   ```bash
   base64 -d ~/kpa.b64 > ~/kpa-deploy.tar.gz && sha256sum ~/kpa-deploy.tar.gz
   rm -rf ~/kpa-deploy && tar -xzf ~/kpa-deploy.tar.gz -C ~ && pkexec bash /home/serveradmin/kpa-deploy/install.sh
   ```
   The checksum must match the one printed in step 1. `pkexec` opens a graphical **Authentication Required** box that shows a dot for each character typed. `sudo` shows nothing while you type, so it is easy to think the terminal is blocked.
4. The installer ends with "Integrated Project Management & Performance is running" (before 2026-11-17: "Employee KPA Management is running"). Afterwards, save a dated copy of the package under `deploy\deployed\<date>-pkn-server\` with a deployment record.

Current deployment: `deploy\deployed\2026-11-12-pkn-server\DEPLOYMENT-RECORD.md`.

## Options

Set these before `sudo` (use `sudo -E` or put them on the same line):

| Variable | Purpose | Default |
|---|---|---|
| `KPA_ADMIN_EMAIL` | First administrator's email | `admin@example.org` |
| `KPA_EXTRA_ORIGINS` | Extra addresses users will type, comma separated, e.g. `http://kpa.rsp.local` | none |
| `KPA_HTTP_PORT` | Port nginx listens on | `80` |

Example: `sudo KPA_EXTRA_ORIGINS=http://kpa.rsp.local bash kpa-deploy/install.sh`

Sign-in only works from the addresses the installer lists (the server name and its IP addresses). If the server's IP changes or you add a DNS name, run the installer again.

## Where things are

| Item | Location |
|---|---|
| Application | `/opt/kpa` |
| Configuration and secrets | `/opt/kpa/backend/.env` (readable only by the `kpa` service user) |
| API service | `systemctl status kpa-backend`, logs: `journalctl -u kpa-backend` |
| Web server | `/etc/nginx/sites-available/kpa` |
| Backups | `/var/backups/kpa`, nightly at 01:30, kept 30 days |

## Restore a backup

```bash
sudo systemctl stop kpa-backend
sudo -u postgres dropdb kpa
sudo -u postgres createdb --owner kpa_owner kpa
sudo -u postgres pg_restore --no-owner --role=kpa_owner -d kpa /var/backups/kpa/<file>.dump
sudo -u postgres psql -d kpa -f ~/kpa-deploy/grants.sql
sudo systemctl start kpa-backend
```

## Notes

- The site is plain HTTP, which is acceptable on a closed LAN only. For access from outside the LAN, put HTTPS in front and set `COOKIE_SECURE=true` in `/opt/kpa/backend/.env`.
- Password-reset email needs SMTP settings in `.env` (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`), then `sudo systemctl restart kpa-backend`.
- Copy the files in `/var/backups/kpa` to another machine regularly.
