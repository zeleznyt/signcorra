<p align="center">
  <img src="docs/linked_teal_video_frames.png" alt="SignCorra logo" width="192">
</p>

# SignCorra

**Sign Correspondence Annotation Tool** · v0.3.0-beta.14

Compare dictionary-like video resources and record exact video correspondences.
Built for reviewing lexical overlap in sign-language resources, including low-resource settings.

| Review | Reproduce | Collaborate |
|---|---|---|
| Multiple resources and alternative labels | Exact matching by default; optional normalization | Shared progress and reviewer attribution |
| Match / partial match per video | Frozen catalogs and exact reference IDs | Autosave, revision history and conflict detection |
| Search, paused preload, synchronized-start controls | Read-only originals; audited playback copies | Local browser or remote SSH access |

**Collaboration:** one shared server; edits to different clips merge automatically.
A conflicting clip is preserved for recovery while other clips can still save.
Use **Import batch backup** or **Recover drafts** to preview changes and explicitly
choose server, backup, manual resolution or defer. Nothing is silently overwritten.
[Recovery guide](docs/ANNOTATING.md#restore-a-backup-or-pending-draft).

**Versions:** the header shows the app version (from `VERSION`). “Revision 111”
means saved annotation snapshot 111 of the current batch, not a software version.
Each batch has its own revision sequence; saved changes retain JSON snapshots in
`<annotation-directory>/history/<batch>/00000111.json`. A revision can contain
changes to several clips, so it is not a count of annotated videos.

**Desktop preview:** native packages are being validated for Windows 10/11 x64
and Linux. Test a synthetic assignment before using a research review package.

## Choose your workflow

| Workflow | Start here |
|---|---|
| Review a supplied offline assignment | Open **SignCorra.exe**; [short reviewer guide](docs/OFFLINE_REVIEW.md#for-the-reviewer) |
| Prepare/import an expert assignment | [Coordinator guide](docs/OFFLINE_REVIEW.md#for-the-coordinator) |
| Compare your own resources locally or remotely | Setup below, then [resource configuration](docs/RESOURCES.md) |

Prepared desktop assignments need no Python, FFmpeg or SSH setup on the reviewer's
computer. Closing the last desktop tab stops its local service after a short
grace; reopening preserves saved work and offers recovery for unsent drafts.
Export results supports unfinished progress snapshots; Import progress previews
changes before restoring them into the same project.
The desktop runs the interface locally and streams JSON/videos through personal
SSH (native or WSL). Shared saves remain transactional on remote storage; [remote desktop guide](docs/OFFLINE_REVIEW.md#connect-to-an-existing-remote-server).
The welcome screen includes setup overlays and a downloadable data-only
service bundle. Choose Direct SSH (key/agent or password where permitted) for
ordinary servers, or the cluster bridge for allocated nodes. No scheduler is
needed for ordinary SSH servers. [Connection and key setup](docs/REMOTE_SETUP.md). Existing compatible servers can supply data without a restart.
Source launchers and the full shared annotation interface remain available.

## Try locally

Python **3.10+**, FFmpeg with **libx264/bwdif**, and ffprobe. Server runs on Linux/macOS; browsers can run on Windows, Linux or macOS. On Windows, host locally in WSL or connect to a remote server with PowerShell.

```bash
python3 examples/create_demo.py --output ../demo
python3 server.py --config ../demo/config.json
```

Open **http://127.0.0.1:8787**. Demo clips are synthetic color patterns, not signs.

| I want to… | Guide |
|---|---|
| Annotate, search, resume or export | [Annotator guide](docs/ANNOTATING.md) |
| Connect through Linux/WSL or PowerShell | [Access and deployment](docs/DEPLOYMENT.md) |
| Link my own videos and labels | [Resource configuration](docs/RESOURCES.md) |
| Export evidence and freeze a research result | [Exports and reproducibility](docs/EXPORTS.md) |
| Extend the app or reproduce a review | [Architecture and evidence](docs/DEVELOPING.md) |

```mermaid
flowchart LR
  R[Resource manifests + media roots] --> C[Frozen candidate catalog]
  C --> U[Browser review]
  U --> D[Versioned decisions]
  D --> E[Explicit export / expert adjudication]
```

**Partial match is evidence for discussion, not automatic label acceptance.**
Reviewing a supplied candidate set does not establish complete dictionary overlap.

MIT licensed. Please cite the software and accompanying paper when available; see [CITATION.cff](CITATION.cff).
