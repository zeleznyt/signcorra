# SignCorra

**Sign Correspondence Annotation Tool** · v0.2.1

Compare dictionary-like video resources and record exact video correspondences.
Built for reviewing lexical overlap in sign-language resources, including low-resource settings.

| Perspective | What SignCorra represents |
|---|---|
| Practical | A visual workbench for comparing exact video recordings and annotating their correspondence. |
| Linguistic | A way to examine shared signed forms and meaningful variation beyond written labels. |
| Research | Traceable human judgements, including full matches, partial matches and unresolved cases. |
| Collaborative | Reviewers building a shared map of relationships across independently collected resources. |
| Abstract | Connection without erasing difference: separate collections brought into dialogue. |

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

## Proposed logo

**Two simple rounded video frames connected by a short shared stroke:** a compact
symbol for correspondence between resources. Use the same symbol alone in the
browser tab and beside **SignCorra** in the README. Deep teal with a lighter teal
accent; bold geometry, generous spacing and a transparent background.

| Asset | Generation / export size | Intended display |
|---|---|---|
| Standalone symbol | **1024 × 1024 px** PNG; SVG master if available | App icon and source for small exports |
| Browser-tab icon | **16 × 16, 32 × 32, 48 × 48 px** PNG; optional multi-size ICO | Symbol only, optically simplified at small sizes |
| README logo with name | **2048 × 512 px** PNG; SVG preferred | About **512 × 128 px** |

The symbol must remain recognizable at **16 px**, including in one color. Keep
text out of the favicon. [Full app description and copyable generation prompt](docs/BRANDING.md).

MIT licensed. Please cite the software and accompanying paper when available; see [CITATION.cff](CITATION.cff).
