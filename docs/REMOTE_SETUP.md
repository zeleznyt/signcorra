# Remote data service

The desktop supplies HTML/JavaScript, playback controls and annotation interaction.
The remote service supplies catalog JSON, video byte ranges and transactional JSON
storage. Save validation, concurrent merge, backups and revision history stay next
to the shared files. Originals remain read-only; permitted playback conversions
write only to the configured cache. No dataset is downloaded in full by Connect.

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

   The desktop's managed connector uses the bridge's generated connection metadata;
   a custom tunnel alone does not generate that file.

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
