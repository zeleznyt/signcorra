# Offline expert review

## For the reviewer

1. Extract the complete supplied folder using **Extract all**. Keep the videos and
   app together; launching directly inside a ZIP is not supported.
2. Open **SignCorra.exe** on Windows. The browser opens locally. No SSH, cluster
   account, Python installation or FFmpeg installation is needed for this package.
3. The welcome screen shows the supplied project. Confirm your annotator name
   and choose Simple or Advanced, then **Start reviewing**. Use **YES**
   or **NO** for each source/reference comparison and add any useful comment.
4. **Previous**, **Next** and **Next unfinished** let you revisit comparisons.
   Work saves on this computer. The next launch resumes the same project.
5. **Export results** downloads final JSON when every comparison has a
   YES/NO decision, or a clearly marked progress JSON while review is incomplete. Save it outside the review folder and send it to the coordinator.
6. Use **Save & exit**. The app stops playback and shows a closed screen. Keep the folder until the coordinator confirms import; then
   it can be deleted. Deleting the project also deletes its local progress/history.

Simple and Advanced modes use the same decisions and revision history. Simple
shows one pair at a time. Advanced reuses the original matching page, with the
source on the left and reference-class rows on the right, plus navigation, search
and synchronized-start controls. Expert assignments finish with YES/NO and a comment
per reference; original source notes are read-only context. It never
broadens the assignment. Changing mode or
annotator preference does not reattribute earlier decisions. If another expert
edits a decision/comment, its latest attribution changes and prior versions remain
in local history. A comment without YES/NO does not complete the comparison.

The welcome screen lists recent projects and lets you choose the annotator and
mode before starting. Choosing a project restores its settings without entering
review immediately. Start/Continue reviewing opens the selected mode.

Recent projects let you switch between supplied projects. Each remembers its own
annotator, mode, last comparison, speed and loop settings. **Open project** uses a
native folder dialog in desktop builds. Choose the supplied package folder or
its inner `project` folder. While the picker is open, check the Windows taskbar
if you cannot see it. The picker starts in `projects/` beside the executable (or beside the executable
when that directory is absent), independently of the shell working directory.
The technical path field is shown for command-line/headless use and accepts
`project/project.json`. A missing/moved
folder needs locating, not recreating: never discard existing progress to reopen it.

The local workspace can recover unsent browser edits explicitly. If a red save
error appears, keep the page open and download the unsent backup before retrying.
The normal final export reads saved work and refuses incomplete assignments.

## For the coordinator

Finish the initial review and agree a freeze before creating the final package.
The export scope is **yellow reference-video selections**, not source-card colors.
Include the necessary source clips as comparison context. A reference can be green
for one source but yellow for another: it is included only for its assigned yellow
relationship, and a physical video shared by tasks is copied once.

Obtain the target OS's desktop runtime, extract it, and run from the source tree:

```bash
python3 scripts/export_review.py \
  --config /workspace/deployment/config.json \
  --runtime /downloads/SignCorra \
  --output /workspace/exports/review-package
```

This creates:

```text
review-package/
  SignCorra.exe              Windows runtime (Linux runtime is named SignCorra)
  app/                      Bundled runtime and app/source/ source snapshot
  videos/source/            Source comparison clips
  videos/reference/         Assigned reference clips only
  project/project.json      Immutable assignment, IDs and baselines
  project/progress.json     Created locally during review
  project/history/          Local review revisions
  results/                  Optional destination for returned results
  READ_ME_FIRST.txt
```

All generated filenames avoid spaces and unsafe namespace characters. Original
IDs remain unchanged in metadata. No SSH credentials, original storage paths or
personal connection profiles are needed in the package. Real study data never
belong in the public software repository or public build artifacts.

Item-level issues with **no yellow reference video** need a separate decision.
The exporter stops rather than silently dropping them. Use `--other-issues separate`
only after deciding to keep those cases on a separate coordinator list. This does
not include green/red reference recordings. The `separate_issues` list remains in
the project manifest. `--allow-incomplete` is for an explicitly intended pilot;
it is not a substitute for freezing a final annotation set.

If playback copies are missing, the operator export prepares them using the
existing configured media toolchain; the reviewer package itself never converts
videos. Do not mix catalogs or change reference order. The exporter checks that
input snapshots did not change during copying, and registers the assignment under
`<decisions_dir>/expert_packages/<project_id>/project.json`. Preserve this registry
with the original snapshots: return import trusts registered scope, not scope
invented inside a returned file.

Without `--runtime` the command produces a data project only. This developer
project can be opened with `python3 desktop.py --project /path/project/project.json`;
it is not a ready-to-launch Windows distribution.

## Import the returned JSON

In the original shared app, enter your coordinator reviewer name and use **Import
expert results**. Preview each assigned comparison and its comment. Independent
partial-to-YES/NO results are ready to apply; same-pair changes since assignment
require **Keep current**, **Use expert** or **Defer**. Refresh stale previews.

Only assigned pairs change. Existing green/red reference choices, unrelated notes
and original reviewer attribution remain. Expert names, dates, comments, result
hash and import attribution are recorded separately under `expert_reviews`.
For legacy snapshots that inherited a batch-level reviewer, import records that
existing reviewer explicitly on the raw item before changing the batch editor.
Manual source-level issues remain unresolved until explicitly handled. Returning
YES/NO for a reference is not an implicit class-level benchmark scoring policy.

Original uploads and preview/commit evidence are retained. Reimporting the same
result is idempotent. Batch writes are individually atomic; a crash between batches
can be retried using per-pair import receipts. Keep originals and adjudicated
versions for the paper. Do not treat the shared initial pass as independent
inter-annotator agreement data.

## Platform validation

The Windows desktop target is **Windows 10/11 x64**; Linux is a separate native
build using the same project format. Build and automated checks on hosted Windows
runners do not replace a real Windows 10/11 browser/folder-dialog test. Test the
complete workflow on a colleague's machine before giving a real assignment to an
expert. Other OS versions/architectures need separate validation.

## Preview scope and next stages

The desktop beta opens **prepared review projects**. Advanced reuses the original
matching interface, restricted to its prepared scope. Complete prepared matching projects also
support all supplied candidate classes and Match / Partial match / No in Advanced.
Their source comments/issues are editable; expert source context is read-only.
Simple retains YES/NO and displays any existing partial decision without changing
it merely by switching modes. Matching results use a separate schema and cannot
be imported as expert adjudications. New local-resource setup remains a planned
stage. The welcome screen now connects to existing remote servers using native
OpenSSH or WSL; see the remote desktop guide below. It does not submit server
jobs. Existing shell/PowerShell connectors remain valid.

The runtime is unsigned. Windows may show publisher/reputation prompts; managed
computers may require their normal administrator approval. Test distribution on
the intended computer before scheduling expert review. No installer or administrator
rights are required by the app itself. Extract into a writable local folder,
keep its files together, and avoid using simultaneous copies of the same assignment.

On Windows, extract the Windows package onto a writable Windows drive and open
SignCorra.exe from File Explorer. Running it against files inside WSL is not
the tested Windows workflow; a filesystem locking failure need not mean another
instance is actually running. Closing the last app tab stops the local service after a **0.5-second grace**.
This short grace does not increase polling or slow annotation. A refresh may
reconnect within it, but a slower refresh/reopen requires the launcher; after it,
double-click the executable again. Other open app tabs keep the service alive.
Save & exit flushes changes and closes this tab immediately; it leaves other tabs
running. The shared remote server is unaffected by local desktop tab closure.

Synthetic pilot clips test the software, not linguistic decisions. A static colour
clip in an older pilot is intentional test media, not a missing research video.


## Switching modes and updating the runtime

Mode changes, Projects, final export and Save & exit first ask Advanced to flush
its pending writes. The shell rereads the same saved pair records before opening
Simple. A failed or conflicted save keeps Advanced mounted; preserve its pending
backup rather than closing the browser. The Advanced batch-backup control is a
recovery/diagnostic copy; it can be previewed with Import batch backup or Recover drafts. Comments are
part of conflict detection. Choose saved, backup or defer explicitly when they
differ. The header's Export results produces final expert-results JSON when complete,
or a progress snapshot while unfinished. Only final results enter expert import.

Both modes preserve original reference numbers, including gaps. Baseline recordings
outside the assignment are not displayed, served or judged. A group edit validates
all comparisons before one history revision. Changing view or name preferences
never transfers credit for unchanged decisions to the current editor.

A runtime upgrade does not require replacing project metadata or videos. Keep a
backup of the existing project and replace only the executable/app runtime, or
open the old project folder from a separately extracted new runtime after closing
the old app. Do not copy a fresh demo project's metadata over real saved work.

An ordinary relaunch selects the last opened project, including a different
supplied folder chosen earlier. Double-clicking an already running launcher
reopens that workspace rather than forcing its bundled default project.

## Prepared projects beside the executable

A distributor can place independent prepared datasets under `projects/`:

```text
SignCorra.exe
app/
projects/
  default.json              {"path":"example/project/project.json"}
  example/
    project/project.json
    videos/source/
    videos/reference/
  another-project/...
```

The welcome screen lists these datasets and recent external projects. Its single
Start/Continue reviewing button opens the selected project after confirming the
name and mode. Never overwrite an existing project's progress when updating data.
`portable.build_matching` prepares all visible candidate classes/signers with
stable original numbers; `portable.build_review` prepares only assigned yellow
relationships. Their scopes and export schemas are intentionally different.
A projection marked `debug_only` is a software test, not a replacement research
annotation or a final expert assignment.

## Closing, recovery and local processes

Each root browser tab holds an authenticated connection. Background tabs remain
open without relying on throttled browser timers. After the last connection
closes, the launcher waits about half a second and finishes active saves before releasing
its project lock. Immediate relaunch reuses the service; a relaunch during final
shutdown waits for the old lock before starting. The preferred local port is
remembered. With no browser connection after launch, startup expires after 60
seconds. Developer overrides: `--idle-timeout`, `--startup-timeout`, `--keep-alive`.

Autosaved annotations are in `project/progress.json` and `project/history/`.
Unsent edits also have browser storage and separate ordered checkpoints in
`project/browser-drafts/`; they never count as completed annotations. These
checkpoints allow explicit recovery even if the next launch uses another port.
Simple offers Recover unsent work; Advanced has Recover drafts in Tools. Saved
content is deduplicated; differing content requires confirmation/preview. Declining
restoration keeps the draft for later. Keep the red save-error warning in mind:
closing the tab does not turn an unsent draft into a saved annotation. During a
save error, download a backup before leaving whenever possible.

A tab cannot restart an executable after its process has exited. Use the launcher
again after the grace. Forced OS termination or a machine crash before a write
reaches disk is outside the graceful-close guarantee.

## Comparison question and comments

Simple asks whether the displayed source and reference videos show the same form
of signing. YES/NO records this exact pair; a match to any candidate reference is
evidence of a source correspondence, while NO for one reference does not reject
other candidates. This does not automatically establish a synonym association or
benchmark scoring rule.

Below the centered answers, previous source/reference comments appear as read-only
context when present. One always-visible expert comment field records additional
information about the comparison. It is the same per-pair comment edited in
Advanced, never a copy that must be synchronized manually. Advanced source comments
are always visible; expert baseline source context remains read-only. Reference
comment blocks open together within their class row and start open if that row
already contains comments. Existing outcomes are derived from matching-project
choices in either mode, preserving manual uncertainty/unusable/other flags. These derived checkboxes are read-only in prepared matching projects; manual
review issue flags remain editable. No matching videos is automatic only after
all supplied references are explicitly NO.

The welcome screen highlights the current project. Its project list shows local
last-opened dates, newest first; supplied projects not yet opened are labelled as
such. The header also identifies the active project while reviewing.

## Exporting unfinished work and remembering Tools

**Export results** works before every comparison is finished. After saving current
edits, it downloads `SignCorra-progress-….json` when any required decision remains.
This uses `signcorra-progress-export-v1`, `final: false`, explicit remaining IDs,
and a record for every supplied comparison. Unanswered entries stay `null`;
comments, original attribution, source context, reference IDs/numbers, review
revision and resume preferences are preserved. An expert Partial match also stays
unfinished until YES/NO. A complete review exports the usual final-results schema.

A progress export is a saved-data snapshot, **not a final expert result or an
automatic restore**. The desktop Import progress action previews it for explicit
restoration into the same prepared project. Final coordinator expert import still
rejects unfinished files. Resume from the original project folder or restore via
Import progress; Advanced batch backups/Recover drafts remain available. Keep the project until final import is
confirmed. Failed saves remain a separate unsent-work problem; preserve/recover
those drafts before exporting rather than assuming an export includes them.

Tools expansion is remembered per project in `project/view-settings.json`, separate
from annotation revisions. It survives mode/project switches, runtime updates and
loopback-port changes when reopening that project. Source review/issues stays
visible in matching projects; expert assignments keep their restricted scope.

## Restore exported progress or results

Use **Import progress** in either desktop mode and select an exported JSON. Current
edits must save before preview. The immutable project/catalog and exact comparison
IDs/number mapping must match; this does not create a project from arbitrary data.
Completed results for that same project are also supported.

The preview compares saved and imported decisions/comments and editable source
context. Exact source/reference IDs distinguish clips with identical labels. Different nonempty evidence requires an explicit choice: **Keep saved**,
**Use imported**, or **Defer**. Blank imported entries default to keeping saved
answers. Choosing imported explicitly can clear a saved answer. Unchanged rows
keep their attribution. Source context remains read-only in expert assignments;
matching-project source notes/manual issues can be restored. Original imported
reviewer/time are retained; the restoring actor is recorded separately. Clearing
an originally blank source context records the clearing actor when no original
source author exists. Local annotator/view preferences are never replaced.

All selected changes validate before one revision is saved. If saved work changes
after preview, refresh the preview before applying. Original upload bytes and
resolution evidence remain in `project/progress-imports/`; deferred rows stay
unchanged and can be revisited by selecting the same file. Successful token retries
are idempotent. A crash before recording completion requires a fresh preview,
which compares evidence again rather than replaying blindly. This is separate
from the coordinator's registered-assignment adjudication import into a study.

**Left/Right arrows** move to the previous/next comparison in Simple, or source
in Advanced. They do not navigate while typing, selecting form values, seeking a
video, using modifier keys, or reviewing an import/recovery dialog. Navigation
preserves pending edits using the same workflow as the on-screen buttons.
Tools and Batch progress expansion are both saved per project. Last-opened dates
appear on the right of project entries in the browser's local date/time format.

Software-test expert pilots can carry `debug_only: true`. They retain expert-mode
scope and exports but are explicitly refused by the production adjudication
importer, even if mistakenly registered. Use a properly frozen/registered final
assignment for research decisions.

## Selection, opening and playback

Clicking a project highlights/selects it and restores its settings without changing
its last-opened date or recent-list order. Only Start/Continue reviewing records
an opening. The last selected project and last reviewed project are separate
personal settings; selecting an older entry keeps it in place until review starts.

Both modes have one Resume/Pause control that follows actual video playback,
including individual player controls. Play all from start and Reset remain
separate in Advanced. Selection markers stay beside their button text.

## Connect to an existing remote server

On the welcome screen expand **Connect to a remote server**. Supply a name,
frontend hostname, your own SSH username and the absolute shared connection JSON
path supplied by the deployment operator. This is a path on the remote Linux
server, not a local Windows file or a video directory; the app cannot infer it
from your SSH username. Choose **Native OpenSSH**, or **WSL on
Windows** to reuse Linux-side keys/configuration instead of copying keys into
Windows. An optional key path selects your own key; blank uses SSH defaults/agent.
For custom jump-host identities, configure your own OpenSSH configuration as with
the existing shell/PowerShell connectors. No password/passphrase/key contents are
saved; profile fields are nonsecret local settings only.

The shared application job must already be running. This GUI does not guess PBS,
Slurm, storage permissions or deployment start commands. Follow the deployment's
server launcher guide when the connection file is absent. Only one person needs
to start a shared server; each reviewer connects with their own frontend account
and authorized client key.

Choose Connect, then complete password, passphrase and fingerprint prompts in the
visible SSH console. Frontend password authentication may be available; the
private service hop requires your authorized key/agent. The app verifies HTTP
readiness before showing the remote workspace. The interface is supplied by the local desktop; only JSON and video ranges pass
through the tunnel. Older compatible servers may still have a web interface,
but the desktop does not load it.
Existing shared-server saves, review attribution and conflict handling stay there.
This does not copy the dataset to your PC or mount remote folders in Explorer.

Keep the console open. Disconnect first lets the loaded frame warn about unsaved
work before stopping this app's SSH tunnel; a cancelled leave keeps it connected.
A lost connection leaves the loaded page available so you can preserve its browser
backup. One SSH connection is shared by this desktop process's remote tabs: save
work in all of them before Disconnect. Closing the last desktop tab stops its local
service and owned tunnel after the ordinary grace, **not the shared server job**.
A launcher heartbeat/cancel file bounds orphaned worker lifetime if the launcher
crashes. The preferred local tunnel port is retained per profile to keep browser
recovery storage stable; an occupied port requires a free fallback.

Remote prerequisites are OpenSSH and a usable interactive console. Linux desktop
launch supports xterm, GNOME Terminal, Konsole or XFCE Terminal. WSL mode requires
an existing WSL distribution with Python 3 and SSH; key paths refer to that Linux
environment. Shell-only SSH-agent variables may require an explicit key/passphrase
or your existing SSH configuration. Native Windows includes the Python console
helper, so it needs no separate Python install. No new key generation, key copying,
password storage, SSH host-check bypass or scheduler submission is automatic.
Automated checks use fake SSH/local HTTP and a separate-origin browser fixture;
actual Windows/WSL authentication/networking still requires a user-side test.


Saved remote connections also appear in the welcome project list, labelled Remote
alongside Local entries. Selecting an entry restores its connection fields without
changing its last-opened date; Resume remote project opens the SSH console. Only a
verified ready connection records an opening. The last selection survives relaunch
and does not automatically authenticate. Current remote entries represent one
deployment/connection each, not projects discovered by browsing a cluster. The
remote matching interface runs locally; reviewer, source/batch position and
playback settings are private desktop preferences per connection. Remote projects offer Simple/Advanced and annotator selection on the welcome
screen and in the header, just like local projects. Projects saves and disconnects
the current tunnel before returning to the welcome screen. Both presentations
use the same exact-numbered clip decisions; switching mode does not infer answers.


## Local interface with remote storage

The connection settings include **Setup guide · what to run remotely**, a separate
in-app instruction page and a **Download remote service ZIP** link. See also
[remote setup](REMOTE_SETUP.md). No shell command, job submission or software
installation happens automatically. A compatible existing full server can be
used during transition; all UI assets still come from the desktop. Switching the
remote job itself to the source-only data service is a separate scheduled cutover
with the same catalog/annotation paths, not a required UI upgrade step.

The desktop pins each data route to the current SSH session. Reconnect invalidates
old-session URLs so stale tabs cannot write to another deployment. Video responses
stream with byte ranges; an entire dataset is not copied. JSON status codes and
conflict previews are preserved. Accepted decisions/history live remotely, while
personal preferences and redundant sequence-guarded pending copies live in the
local private app state. Recover drafts uses explicit preview/resolution; these
local copies are never accepted automatically. Save/Disconnect flushes the view
before stopping the tunnel; a failed save keeps the workspace available.


Remote Simple shows one source/reference comparison, YES/NO, source-comment context
and a comparison-comment field. Previous/Next and arrow shortcuts preserve the
original reference numbers and sample scope. Partial matches remain visibly partial
until explicitly changed. Advanced uses the same compact layout as local projects,
including Match/Partial match/No and source comments/issues. Name, mode, comparison
position, speed and panel expansion are personal settings per saved connection.

Per-reference comments require the service capability `pair-comments-v1`. The
current service bundle supports it and preserves comments in whole-clip merge,
revision history and conflict resolution. Older services can still save decisions
and source notes; comparison comments are disabled with an upgrade explanation,
never silently discarded. A service upgrade keeps the same private data paths and
requires a coordinated saved-work restart; desktop mode switching itself does not.
