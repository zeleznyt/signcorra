# Access and deployment

## Local media: no bridge

Install Python 3.10+, FFmpeg with libx264/bwdif, and ffprobe on a Linux/macOS host (or WSL). Configure manifests and media roots as in [Resources](RESOURCES.md), then:

```bash
python3 server.py --config /path/to/config.json --check
python3 server.py --config /path/to/config.json
```

Open `http://127.0.0.1:8787`. On a Windows machine hosting in WSL, open the same address in the Windows browser when WSL localhost forwarding is available. Stop with Ctrl+C. Saved decisions remain; use the same configuration to resume. Browser playback requires H264 support.

All HTTP is bound to loopback. The app has no public-web login or per-user authorization. Do not change the bind address to expose it to untrusted networks. A managed reverse proxy with real authentication would be a separate deployment design.

## Remote media: keep data near the server

Use persistent shared storage for source, manifests, decisions, cache and bridge metadata. Each reviewer needs an account able to access the shared project; neither their credentials nor their access to the service owner's home is required by the app. The service job needs read access to every media root and write access to its outputs.

```text
workspace/
  app/                 generic source; safe publication candidate
  deployment/          real config, manifests, public key list, bridge metadata
    service-private/USER/  owner-only server host key and runtime key copy
  annotations/         current decisions and all revision history
  cache/               regenerable playback and private audits
  logs/                private runtime logs
```

Configure `remote` in the server file:

```json
{
  "remote": {
    "bridge_dir": "bridge",
    "private_dir": "service-private/{user}",
    "authorized_keys": "authorized_keys",
    "ssh_port": 22087,
    "sshd": "/usr/sbin/sshd",
    "strict_modes": true
  }
}
```

Each value is relative to the server config unless absolute. Add reviewers' **public** key lines to the shared `authorized_keys` file. Never copy their private keys. Use `service-private/{user}` so the launcher creates a distinct owner-private directory for each service account (mode 0700). The shared bridge lock is acquired before any private directory is accessed; a duplicate job exits with an already-running message. The launcher refuses unsafe private-directory access. For alternating service owners, configure shared cache files as described in [Resources](RESOURCES.md#shared-playback-cache). Do not make one account’s private directory group-readable to let someone else start a job. A different service owner generates a different server host key; verify the new fingerprint rather than bypassing a host-key warning.

Start on a host permitted to serve media:

```bash
python3 remote.py --config /shared/workspace/deployment/config.json
```

For scheduled hosts, adapt `examples/serve.pbs` or `examples/serve.slurm`; choose your own queue, resource sizes, walltime, module setup and log paths. The app does not submit jobs itself. An example allocation is four CPUs and 8 GB; browser demand/conversion speed determines the appropriate size. Only two transcodes run concurrently.

`remote.py` starts HTTP and a private sshd, checks readiness, then writes `bridge/connection.json`. That shared file contains the allocated host, ports, job identifier, service username and public host-key fingerprint. It contains no private keys. It is removed on normal shutdown. Both services stop if either fails. Saved decisions and caches must outlive the allocated job.

Private SSH permits only local forwarding to this app's loopback port. Shell sessions and agent/X11/remote/Unix-socket forwarding are disabled. Frontend users authenticate as themselves, while the app service accepts their explicitly authorized key under its service account. The launcher adds key restrictions. Restart to reload the reviewer key list.

Some network filesystems report ancestor ownership in a form rejected by OpenSSH StrictModes. `strict_modes: false` is an explicit site-specific workaround, not the default: use it only with a verified private 0700 directory and trusted project writers. The key and server source must not be writable by untrusted users. Do not change unrelated filesystem permissions to make a tunnel work.

## Linux / WSL / macOS client

Copy `scripts/connect.sh` to your computer. OpenSSH and Python 3 are needed locally:

```bash
bash connect.sh YOUR_USER@YOUR_FRONTEND /shared/workspace/deployment/bridge/connection.json
```

An optional third argument is your local private-key path; fourth is local HTTP port:

```bash
bash connect.sh YOUR_USER@YOUR_FRONTEND /shared/workspace/deployment/bridge/connection.json ~/.ssh/your_key 8787
```

The SSH jump process uses your normal SSH configuration. If the frontend needs a custom identity, also configure it in `~/.ssh/config`. Verify the displayed private server host-key fingerprint through the trusted frontend before accepting a new host key. After SSH authentication and a successful HTTP readiness check, the connector prints **Connected. Open http://127.0.0.1:8787/**. Keep the terminal open and browse that URL. A timeout is reported separately and is not a success message.

## Windows PowerShell client

Use Windows OpenSSH and `scripts/connect.ps1`; no local Python is required:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\connect.ps1 -Frontend YOUR_USER@YOUR_FRONTEND -Endpoint /shared/workspace/deployment/bridge/connection.json
```

Optional `-KeyPath "C:\Users\YOUR_NAME\.ssh\your_key"` and `-LocalPort 8787` select identity and port. If your key exists only in WSL, run the Linux connector inside WSL instead, or authorize a separate Windows public key. Do not generate or replace an existing key merely because another shell cannot find it. Custom frontend identity selection belongs in Windows SSH configuration too.

The execution-policy flag affects that PowerShell invocation only. Verify the host fingerprint. After authentication, a background readiness check prints **Connected. Open http://127.0.0.1:8787/** when the app responds; keep the window open and open that URL. The embedded probe does not require Python on Windows. Ctrl+C closes the tunnel, not the server job.

## Collaboration and operational checks

Project administrators arrange shared filesystem access. The app does not grant OS accounts or edit ACLs. Collaborators can share code, data, annotation snapshots and logs without sharing account passwords or user private keys. Anyone permitted to edit the running source is trusted with its service process.

Before a real session, verify source filenames, an ordinary clip, an interlaced clip if applicable, seek/play/pause/speed, Match/Partial match, name persistence, saving/reloading, a second batch, stale-tab conflicts, tunnel reconnection and restart persistence. Check a second account independently; owner access is not evidence of collaborator access.

| Symptom | Check |
|---|---|
| Connection file absent | Job is queued, failed, or still starting; inspect private logs |
| Permission denied (publickey) | Actual key offered by this shell, authorized public key, sshd/PAM log and filesystem ownership |
| Frontend works but app SSH fails | Service-user field, host/port reachability, frontend forwarding policy |
| Video conversion fails | Job FFmpeg/libx264/bwdif availability, field order, source decode and cache permissions |
| Blank page after deployment update | Save pending edits, then refresh; do not reuse another catalog's decision directory |
| Same clip changed elsewhere | Use Recover drafts to preview and resolve; independent clips can keep saving |

After a connector update, download the new local script again; refreshing the browser updates only the web interface, not your local connector. The readiness probe is started asynchronously by OpenSSH LocalCommand after authentication so it does not block the SSH forwarding loop.


## SSH identity when service owners alternate

Current connectors set `HostKeyAlias` from a SHA-256 hash of frontend login,
endpoint path and service username. Linux/WSL and PowerShell use the same algorithm.
A service owner's host key is therefore remembered separately for each project,
independently of which allocated node hosts it. The first connection for each
identity still requires fingerprint verification. An unexpected replacement of
that same owner's key still triggers OpenSSH's changed-key protection. Frontend
host checking remains unchanged; strict checking is never disabled.

After upgrading an older connector, download it again. Its first alias-based
connection prompts once even if the old node/port key was previously trusted.
Compare the fingerprint with the shared connection metadata obtained through the
trusted frontend. Old node/port entries may remain; the updated connector does
not use them for the app endpoint. Removing one explicit old `[host]:port` entry
does not remove other hosts, ports, or your personal authentication key.
