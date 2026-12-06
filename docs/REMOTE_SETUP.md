# Remote data service

The desktop supplies HTML/JavaScript, playback controls and annotation interaction.
The remote service supplies catalog JSON, video byte ranges and transactional JSON
storage. Save validation, concurrent merge, backups and revision history stay next
to the shared files. Originals remain read-only; permitted playback conversions
write only to the configured cache. No dataset is downloaded in full by Connect.

## Choose local, ordinary SSH or cluster access

| Data location | Desktop choice | What runs remotely | Authentication |
| --- | --- | --- | --- |
| Local folder | Open project folder | Nothing | None |
| Ordinary SSH server | Direct SSH | Loopback data service | Existing key/agent or password if allowed |
| Allocated cluster node | Cluster bridge | Data service + private tunnel-only sshd | Frontend login + authorized project key |

A scheduler is **not** required by SignCorra. Use PBS/Slurm only when your site
requires an allocation. Do not serve data on a login node contrary to site policy.
Setup and instructions open as overlays in the desktop tab; closing them leaves
project selection intact. No password/passphrase is accepted or stored in a form.

### Save setup, then connect

**Setup remote** edits connection settings without needing an annotator name.
Choose **Save setup** to return to welcome; its connection name appears beside
Setup remote and Connect. Choose your annotator name and Simple/Advanced mode,
then **Connect: connection name**. A visible reminder explains when your name is missing. Saving/selecting a shortcut does not update its last-opened date.
Remove an unwanted shortcut with **Remove saved connection** inside setup; this
keeps shared annotations, SSH keys and local recovery copies. Disconnect an active
session before removing its shortcut.

Authentication failures retain technical details and show an actionable warning
at the top of setup, with a shortcut to key onboarding. No-key feedback appears
immediately beside Find existing keys. Cancel connection is shown only while an
attempt is pending. A failed attempt is cleaned up so Connect can retry.
**Copy public key to clipboard** is sufficient for most manual enrollment; saving
a `.pub` file is optional, under a collapsed control. **Show public key** displays
public identity only; it does not authorize access.

### Direct SSH (no connection file)

Prepare the same catalog/resource/config files below, omitting the `remote` block
if only using Direct SSH. On the permitted server run:

```bash
python3 /REMOTE/WORK/SignCorra-remote-service/launch_service.py --config /REMOTE/PROJECT/config.json --direct
```

In the desktop select **Direct SSH**, your SSH host/account, SSH port (usually 22)
and configured data-service port (usually 8787). Choose defaults/agent, a key path,
or password-only. Password-only disables public-key authentication for that
connection; it succeeds only if server policy permits passwords/keyboard-interactive.
The remote service listens on 127.0.0.1 and stays running for all reviewers; closing
a desktop tunnel does not stop it. Shared saves use the same validated locking,
revision and conflict handling as cluster connections.

### Find/reuse/create identities

In setup, choose Native OpenSSH or WSL first: these environments have separate
key paths, agents and known-host files. **Find existing keys** inspects public
files, configured IdentityFile paths and agent public identities; it never reads
private-key bytes. Select an identity or browse a native key path. For WSL enter
a Linux path. **Show public key** may prompt in the console for a passphrase when
no `.pub` file exists. **Create new Ed25519 key** prompts via ssh-keygen and refuses
existing private/public filenames. Keep the default app-specific name or choose
a new filename. Creating a key does not grant remote access.

Copy/save **only the public key**. Authorization is a separate confirmed action:
Direct SSH adds it to the caller's own `~/.ssh/authorized_keys` (site policy may
use a different source). The bridge helper validates that config/endpoint belong
to the same project and appends the public allowlist using existing permissions.
Only the actual service owner can activate the running owner's private allowlist;
a collaborator's submission may require owner activation/restart. The app reports
submission versus activation separately. If auto-enrollment is unavailable, send
the public key to the deployment coordinator. No private-key copying, credential
sharing, permission escalation or password persistence is involved.

SSH stderr remains visible in setup if the console exits. Exit code 255 alone
is generic; use the retained authentication/host-key/path message to diagnose it.
Do not remove host-key entries without verifying the expected fingerprint.

### What “Remote connection file path” means

For **Cluster bridge**, this is the absolute Linux path of the generated
`connection.json` on the frontend/shared filesystem. It is not a Windows file,
a video directory, a key, or a file to create by hand. Default:
`bridge/connection.json` **relative to the directory containing config.json**;
custom `remote.bridge_dir` overrides it. The launch wrapper prints its absolute
path and its path relative to configuration directory and current WORKDIR before
starting/submitting. The service prints the same information in its log. It is
usable only when the service reports Ready. An expired job must be relaunched.

```bash
# Foreground bridge:
python3 /REMOTE/WORK/SignCorra-remote-service/launch_service.py --config /REMOTE/PROJECT/config.json
# Explicit PBS submission with a site-adapted script (Slurm: --scheduler slurm):
python3 /REMOTE/WORK/SignCorra-remote-service/launch_service.py --config /REMOTE/PROJECT/config.json --scheduler pbs --job-script /REMOTE/WORK/SignCorra-remote-service/serve.pbs
```

## Already configured deployment

Start the existing shared job using your deployment's launcher, then connect from
the desktop using your own frontend account, shared `connection.json` path and
existing native/WSL SSH identity. One shared job serves all reviewers. The desktop
uses data APIs only, even when connecting to an older full server: remote HTML and
scripts are neither requested nor executed. The API must advertise clip-merge-v1.
Do not replace a running deployment simply to update the desktop interface.

## Set up another deployment

1. Download **SignCorra-remote-service.zip** from the desktop setup page. Copy it
   to a writable remote work directory using your usual SCP/SFTP client:

   ```bash
   scp SignCorra-remote-service.zip USER@FRONTEND:/REMOTE/WORK/
   ssh USER@FRONTEND
   cd /REMOTE/WORK
   python3 -m zipfile -e SignCorra-remote-service.zip .
   ```

2. Use an existing Python 3.10+ environment. The service uses the Python standard
   library. The cluster SSH bridge additionally needs an available user sshd,
   ssh-keygen, shared storage, and a site that permits that setup. Use your site's
   guidance for dependencies; the app installs nothing or submits jobs itself.

3. Prepare the private resource registry, frozen catalog and `config.json` using
   the resource/deployment guides included in the full app source. A connection
   file is generated at runtime, not a file to invent or select on Windows.
   Configure absolute paths to your existing FFmpeg/ffprobe if uncached originals
   need playback conversion. Keep writable cache/annotations separate from source
   media. Retain the same catalog and annotation paths when upgrading a deployment.
   For example (adapt every path):

   ```json
   {
     "project": "/REMOTE/PROJECT/project.json",
     "catalog": "/REMOTE/PROJECT/catalog.json",
     "cache_dir": "/REMOTE/PROJECT/cache",
     "decisions_dir": "/REMOTE/PROJECT/annotations",
     "ffmpeg": "/EXISTING/TOOLS/ffmpeg",
     "ffprobe": "/EXISTING/TOOLS/ffprobe",
     "port": 8787,
     "remote": {
       "bridge_dir": "/REMOTE/PROJECT/bridge",
       "authorized_keys": "/REMOTE/PROJECT/authorized_keys",
       "private_dir": "/REMOTE/PROJECT/service-private/{user}",
       "ssh_port": 22087
     }
   }
   ```

   Authorized client *public* keys go in `authorized_keys`. Each service owner has
   a separate private host-key directory; do not share private keys/passwords.
   Both reviewers need access to the shared media, cache and annotation paths.

4. On an allowed allocated node, start the SSH bridge and headless data service:

   ```bash
   python3 /REMOTE/WORK/SignCorra-remote-service/remote.py --config /REMOTE/PROJECT/config.json --data-only
   ```

   On a directly reachable host where a site-managed SSH tunnel is already in
   place, the data service alone is:

   ```bash
   python3 /REMOTE/WORK/SignCorra-remote-service/data_service.py --config /REMOTE/PROJECT/config.json
   ```

   Select Direct SSH in the desktop for this service; no connection file is needed.

5. For a scheduler, adapt the supplied `serve.pbs` or `serve.slurm` to site policy.
   Set `SIGNCORRA_APP=/REMOTE/WORK/SignCorra-remote-service` and
   `SIGNCORRA_CONFIG=/REMOTE/PROJECT/config.json` in your job environment. Submit
   using your site's normal scheduler command. For example, after exporting both
   variables: `qsub -v SIGNCORRA_APP,SIGNCORRA_CONFIG serve.pbs` or
   `sbatch --export=ALL serve.slurm`. PBS does not automatically inherit arbitrary
   shell exports. Resource/walltime directives
   are examples, not portable defaults. Only one job may own an annotation store.

6. Once `bridge/connection.json` appears, enter its **remote Linux path** in the
   desktop connection form. Verify the SSH fingerprints and use your own account
   and authorized key. Resume remembers the nonsecret settings; passwords stay in
   the interactive SSH prompt. A job that has expired must be started again.

## Moving an existing deployment to data-only mode

First update all reviewers to a compatible desktop client: the data-only service
does not support direct browser-only use of the old remote UI. Save or back up
pending browser edits, then stop the old job at an agreed time,
then start the new bundle with the **same private config/catalog/annotation/cache
paths** and `--data-only`. Do not copy fresh annotations over existing ones. The
service keeps the original schema, history, reviewer attribution and conflict
protocol. The desktop offers Simple/Advanced for remote and local projects. Per-reference
comments need the current service capability `pair-comments-v1`; older services
keep decisions/source comments but display an explicit comparison-comment upgrade
message. The new bundle includes that capability without rewriting existing data. Desktop updates need not restart this service when the data protocol is
compatible. Upgrading persistence code still needs its own tested rollout.

## Where work lives

Accepted/shared annotations and history remain on remote storage. Personal
reviewer/position/playback preferences and redundant unsent checkpoints are local
private app state. Pending snapshots are never accepted automatically: Recover
drafts previews them against the current remote state and asks how to resolve
conflicts. Preserve backups before changing app folders; do not overwrite project
metadata/progress when updating a desktop runtime. Closing the desktop stops only
its own tunnel; the shared job and other reviewers continue.

Mode-only changes update the local view immediately while autosave continues. They do not clear pending edits or accept conflicts. Reviewer changes and disconnect still flush saved work and recovery/settings first. Identical preference snapshots are not repeatedly written.
