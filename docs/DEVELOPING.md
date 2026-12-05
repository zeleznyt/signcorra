# Architecture, evidence and development

Read module docstrings first: [`catalog.py`](../catalog.py) specifies input/candidate behavior; [`server.py`](../server.py) specifies persistence and playback; [`remote.py`](../remote.py) specifies the optional trust boundary. Browser logic lives in [`viewer.js`](../viewer.js). Detailed examples supplement those source contracts rather than replacing them.

## Components

| Component | Responsibility |
|---|---|
| `catalog.py` | Validate manifests, namespace IDs, freeze candidate order/settings/hashes |
| `review_policy.py` | Interpret confirmed outcomes versus expert-review issues, including legacy snapshots |
| `merge.py` | Conservative semantic three-way planning; missing bases require explicit decisions |
| `server.py` | Read-only media access, playback cache, HTTP ranges, validated durable decisions |
| `viewer.js` / `viewer.html` | Review state, search, playback, status colors and browser-local reviewer preference |
| `desktop.py` / `lifecycle.py` | Local launcher, native project picker, per-tab connections and graceful process shutdown |
| `portable.py` / `matching_workspace.py` | Frozen expert or complete matching projects; one pair store for both views |
| `progress_import.py` | Scope-checked desktop snapshot preview/restore; separate from coordinator adjudication |
| `browser_drafts.py` / `session.js` | Ordered disk checkpoints, explicit recovery and root-tab presence |
| `remote_session.py` / `remote_worker.py` | Desktop-owned visible SSH console, metadata validation, heartbeat/cancel and loopback readiness |
| `remote.py` | Optional tunnel-only sshd + HTTP lifecycle, shared connection file |
| `scripts/connect.*` | Client frontend authentication separate from service identity |
| `scripts/export_decisions.py` | Reviewed evidence export; never automatic relabelling |

## State and provenance

Catalog schema: `signcorra-catalog-v1`. Decision schema: `signcorra-decisions-v1`. Namespace IDs by resource. The catalog hash pins reference numbering; the server refuses another catalog's saved states. Config/project and manifest hashes prevent accidental candidate changes. Machine paths are private deployment configuration.

A current batch snapshot includes raw UI `states`, resolved `decisions`, catalog hash, revision and save time. Whole-item matching preserves original source alternatives without assigning a video to one synonym automatically. Compatibility with per-equivalent state exists for deliberate migrations; do not infer that a whole-item selection validates every translation alternative.

| Resolved field | Meaning |
|---|---|
| `item_matches` | Full-match video numbers and exact reference records |
| `partial_matches` | Separate exact partial-correspondence evidence |
| `accepted_groups` | Resource-qualified classes having full matches only |
| `partial_groups` | Classes containing partial evidence; not accepted automatically |
| `reference_judgements` | `match`, `partial_match`, `not_matched`, `unreviewed` for displayed/explicitly selected references |
| `reference_scope`, `displayed_reference_ids` | What the reviewer was actually shown |
| `needs_adjudication` | Per-video partial evidence or unresolved issue flags warrant discussion; confirmed signer subsets do not |
| `confirmed_outcomes` | Explicit confirmed signer-subset outcome; raw legacy marker preserved |
| `reviewer`, `reviewed_at` | Per-item attribution; original attribution survives another editor saving a batch |

Reviewer preference belongs to the local browser. Batch last-editor metadata must never replace the active reviewer name. Editing evidence clears reviewed status; marking reviewed deliberately records the current reviewer. A reviewer label is self-reported, not authenticated identity.

Server writes history before replacing current state; each write uses temporary files, fsync and atomic replacement. A crash can leave a newer history revision than current state, so the next revision uses the maximum history number. Never overwrite existing history to fill gaps. Older strict clients reject stale batch revisions. Current clients submit dirty clips with individual base revisions; independent edits merge, while same-clip differences are staged for recovery. One process owns a decisions directory through an advisory lock.

CSV field semantics, snapshot freezing and export commands are in
[Exports and reproducibility](EXPORTS.md). Raw JSON and the frozen catalog remain
authoritative; CSV is not a restorable backup.

## Candidate and sampling changes

Exact label identity is the default search policy, not proof of signed-form equivalence. Optional normalization transforms lookup keys, never original text. Explicit candidate lists support external protocols. New manifests/candidate policy require new catalog files and a new decisions location. A migration must verify each item's full ordered reference-ID list, preserve original history, record old/new hashes and resolve any changed membership explicitly. Matching video numbers alone is insufficient evidence of a safe migration.

Sampling uses stable first-record-per-group/speaker catalog order; it does not select the best-quality or linguistically most representative take. Repetitions omitted from the interface remain outside individual review claims. Missing speaker metadata groups under `unknown`; it does not prove one signer.

## Media and cache

Source files are never renamed or processed in place. The server indexes exact manifest-relative paths and refuses traversal/outside-root symlinks. Playback is video-only H264 CRF18/yuv420p, native dimensions/frame count, with explicit source-rate BWDIF only for flagged bff/tff input. Reference resources can carry interlacing fields too. Cache recipe, path, size, mtime and field order determine reuse; audits retain source/output hashes and commands. Cache reuse assumes unchanged metadata; do not change bytes while preserving size/mtime. There is no independent perceptual-equivalence guarantee from browser conversion.

The browser preloads all displayed recordings paused. Synchronized start waits for loading/seeking and then calls play together, but browser rendering/network scheduling is not frame-locked. Search normalization is UI convenience and must not change frozen candidate generation.

## Reproducible verification

```bash
python3 -B -m unittest discover -s tests -v
node tests/test_viewer.js
node tests/test_reviewer.js
node tests/test_browser.js
node tests/test_collaboration.js
bash -n scripts/connect.sh examples/serve.pbs
```

Node is optional for the app, useful for JavaScript checks. Python tests use fake media and real loopback HTTP; they do not claim browser playback or a site's SSH authorization. The synthetic demo enables separate real conversion/HTTP testing. Perform the deployment smoke checks before claiming local/remote access works on a new site.

## Paper and release evidence

Freeze software version, catalog/input hashes, normalization, sampling, reviewer protocol, review coverage, uncertain/partial cases, adjudication policy and export checksums. Keep initial annotation/evaluation versions and record whether review was informed by observed model results. Visible labels mean this interface is not blinded. Complete candidate-set review is not proof of complete resource overlap. Benchmark scoring and expert decisions remain separate downstream policies.

Publish only generic code, documentation and synthetic examples. Exclude real resource names/data, annotations, logs, paths, hostnames, usernames, key material and private research history. Review Git history as well as current files. Author/citation metadata is intentionally separate from operational identity; obtain approved authorship before release. No remote repository or publication is performed by this source tree.

## Autosave and restore protocol

POST /api/state/BATCH with merge=true, dirty states, and matching base_revisions opts into clip-level merging. Each clip retains the revision where its edits began, even if an acknowledgement for another clip arrives first. The server reconstructs the base from immutable history and compares canonical evidence, including full/partial/rejected choices, notes, flags and completed-review attribution. Numeric formatting and empty UI placeholders are ignored. No fields within a conflicting clip are silently combined.

Safe clips save atomically; conflicting incoming work is staged under decisions/recovery/uploads/ and returned as a conflict list. Only those clips are paused in the client. Dirty-generation checks prevent an in-flight response clearing newer local changes. Browser journals use unique page/work IDs so later edits cannot overwrite a pre-refresh checkpoint. Older strict-save clients remain supported. A capability check prevents new patch clients from running against an old server.

POST /api/recovery/preview accepts UTF-8 backup_text or an existing upload_sha256, pins the catalog and creates a durable preview token. Originals are preserved by SHA-256. Existing decision snapshots, pending-browser backups and version-3 pending patches are accepted when catalog/IDs validate. Previewing never changes annotations.

POST /api/recovery/commit takes that token and explicit per-clip resolutions. It rejects a stale target revision. Server/backup choices preserve original attribution; manual combinations become drafts credited to the resolving editor. Commits record upload hash, token and resolutions in revision history. Repeated committed tokens are idempotent. Deferred uploads remain pending; GET /api/recovery/pending lists them. Recovery artifacts share the annotation directory's configured file mode and are private project data, not public source.

Before applying a preview, the client also checks newer local edits. Editing during upload/commit cannot discard the newer draft. Draft editor fields are separate from completed-review attribution, so another batch editor does not take credit for an unchanged draft. This remains a trusted shared app, not a signed multi-party adjudication system.


Playback permissions: `tempfile.mkstemp` starts private regardless of directory
setgid/default permissions. Before publication, `App.video` applies the explicit
`cache_file_mode` to the encoded temporary file and to its atomic audit JSON.
This is independent of `annotation_file_mode`. No server startup chmods existing
files or another owner's artifacts. Administrators handle pre-existing caches.
Connector trust aliases use UTF-8 bytes of `frontend + "\n" + endpoint + "\n" +
service_user`, with a lowercase SHA-256 hex suffix after `signcorra-`. Do not
include job/node IDs or the fingerprint itself: those would respectively cause
needless identity churn or silently create a new identity after a key change.


`review_policy.py` applies the current interpretation on snapshot reads and export
without rewriting historical JSON. Raw `partial_group` remains a compatibility
marker and part of conflict comparisons, but it is a confirmed outcome in the UI.
The client excludes it (and `no_match`) from expert-flag coloring/counts. Old and
new clients can still save the same raw marker; restart the backend to activate
the updated resolved JSON/API policy. Per-video positive/partial/negative evidence,
review attribution and catalog numbering are not changed by this interpretation.


## Portable review workspace

`portable.py` defines immutable pair assignments and local review progress;
`file_lock.py` provides Windows/POSIX one-writer locks; `desktop.py` serves the
loopback workspace and native dialogs; `client_state.py` stores personal recent
projects and nonsecret connection metadata. `review.html`/`review.js` implement
Simple/Advanced views of the same assigned YES/NO evidence. No mode change expands
scope or infers answers. The shared matching interface remains `viewer.*`.

`expert_import.py` validates a registered assignment against the original catalog
hash and full ordered reference-ID list, stores original returned bytes and pins
all target batch revisions before committing pair-scoped changes. Receipt hashes
make retries idempotent. `merge.canonical` includes expert evidence so stale tabs
cannot silently overwrite it. CSV export includes per-reference expert evidence.
The Windows packaged runtime contains only prepared-project playback, not dataset
conversion dependencies. Native builds are made on their target OS in clean CI;
never publish binaries compiled with private workspace paths embedded in them.


The prepared-review browser has two presentations of the same pair records:
Simple displays a pair; Advanced groups assigned references for a source. Comment
debounces are keyed by pair, and navigation/mode change/exit flush every pending
comment before replacing video elements. Save & exit removes media and disables
the old page after the server acknowledges shutdown. Native pickers run on Tk's
main thread with a visible foreground owner; cancellation does not close or replace
the active project. Native focus still needs a real Windows check.

Optional isolated browser verification uses requirements-browser.txt and
scripts/smoke_browser.py. CI uses the hosted runner's existing Google Chrome and uses
only the synthetic playback fixture. It checks actual H264 playback, layouts,
per-reference edits, mode/project switching, export and shutdown, and retains
synthetic screenshots. Playwright is not needed to run SignCorra. Native binary
startup and Win32 folder-dialog interaction remain distinct checks.


## Unified desktop shell and original matching page

The shell starts at project/name/mode selection. Advanced embeds the same
viewer.html/viewer.js assets served by the shared annotation server; it does not
maintain a second imitation of that grid. workspace-bridge.js is injected only
by the authenticated desktop route, never by the normal shared server.

matching_workspace.py adapts a ReviewProject to that page. It retains metadata-only
slots for excluded baseline references so original numbering stays fixed, filters
those slots from display/media access, and validates every submitted choice against
assigned pairs. Both modes write ReviewProject's one progress/history store.
ReviewProject.save_many validates all edits before one atomic revision.

Embedded requests use /matching-api/PROJECT_ID/... and the existing capability
cookie/origin checks. Workspace switching and mutations share its lifecycle lock.
The parent accepts save handshakes only from its exact same-origin frame and
project ID, and refuses to detach an unsaved/conflicted frame. A stable progress
snapshot prevents returning old choices with a newer revision during reads.

Prepared expert packages retain their original initial-review baselines; the
adapter never writes them or the original annotation server. General local-resource setup remains a separate next stage. The remote connection
pilot wraps an already-running server; it does not provision cluster jobs.


Prepared Advanced recovery retains original upload bytes by SHA-256, previews
against known progress-history revisions and requires saved/backup/defer choices
for conflicts, including comment-only conflicts. Its restore writes the same
pair records atomically. Exact stored reviewer/timestamps are retained when the
backup supplies matching original pair evidence; otherwise draft attribution
comes from the backup editor. Stale previews never overwrite newer work.


## Desktop-owned SSH connection lifecycle

`remote_session.py` stores nonsecret profiles and per-launch control files, chooses
a free loopback port and owns one visible console worker. `remote_worker.py` runs
existing OpenSSH, reads connection metadata over the frontend, then forwards to
the private service account with the user’s own authorized identity. Native
Windows packages a console helper; WSL delegates the tracked Python worker into
the existing distribution. Keys and passwords remain with OpenSSH. Never infer
that fake SSH tests validate a real account, agent, fingerprint or cluster.

The root desktop tab retains its normal lease while the separate-origin remote
page is loaded. Disconnect navigates that frame to an origin-bound receipt page
before killing the tunnel, so its native unsaved-work warning can cancel. Only
a matching window/origin/nonce receipt confirms leaving. Generation checks reject
late readiness responses from a previous connection. Lost connections leave the
loaded page intact for backup. A worker heartbeat limits orphan lifetime; none
of these actions stop the shared scheduler job or the remote annotation server.


## Local remote-view transport

`remote_gateway.py` forwards only whitelisted catalog/state/recovery/expert JSON
and ID-based media routes to the SSH manager's pinned loopback endpoint. It never
proxies remote HTML, scripts, cookies or arbitrary URLs. The local capability and
Origin checks wrap every route; forwarded mutations get the tunnel's own Origin.
Range, status409 and bounded streaming survive the gateway. `remote-view.js`
provides a transport to the local viewer without declaring a prepared assignment;
original catalog IDs, reference order and shared matching semantics stay intact.

`remote_client.py` stores per-profile personal preferences and redundant pending
snapshots with sequence tombstones. Local writes stay available when SSH fails;
old-session writes are refused after reconnect. The local view hydrates only
same-catalog/profile pending snapshots into explicit recovery. A successful
preview/commit clears the exact unchanged local record, not another tab's edits.
Disconnect uses an exact-origin/frame/session/request flush handshake.

`data_service.py` removes static/UI routes while retaining tested storage/cache
validation and locking. `remote.py --data-only` starts it with the restricted SSH
bridge. `service_bundle.py` follows explicit local Python imports and includes
generic docs/templates plus file hashes, never private files. Native CI embeds
that ZIP; source runs create it on demand. Existing compatible servers may supply
only APIs during transition, so deploying desktop UI needs no remote restart.
