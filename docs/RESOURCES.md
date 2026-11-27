# Resource configuration

Keep real manifests, paths, labels and decisions outside public source. Examples use only numbered resources. The authoritative builder and schema explanations are in [`catalog.py`](../catalog.py).

A manifest is a UTF-8 JSON list:

```json
[
  {"id": "clip01", "file": "nested/clip01.mp4", "labels": ["alpha", "alternate"], "interlaced": false, "field_order": "progressive"}
]
```

| Field | Rule |
|---|---|
| `id` | Unique within resource; stable across builds |
| `file` | Exact relative filename under the resource's media root; preserve suffix |
| `labels` | All original alternatives; reference records still belong to one class |
| `class_id` | Required for multi-label reference records; otherwise defaults to the single label |
| `speaker` | Optional resource-local identifier; missing becomes `unknown` |
| `interlaced`, `field_order` | Boolean plus `progressive`, `unknown`, `bff` or `tff`; interlaced input requires known bff/tff |
| `candidate_groups` | Optional explicit ordered list of `{resource, class}` candidates (`label` is a single-label compatibility alias); overrides lexical lookup for that item |
| `assigned_group` | Optional previous target `{resource, class}` (or single-label `label`), which must occur in candidates |
| `batch` | Optional frozen batch assignment; otherwise generated in manifest order |

The same manifest format is used for all resources. If an original format has grouped annotations or a different schema, write a small adapter producing this list without changing original files. Retain its code and input hashes privately. No fuzzy or semantic synonym generation is implicit.

## Project file

```json
{
  "title": "Correspondence review",
  "source": "source01",
  "references": ["source02", "source03"],
  "resources": [
    {"id": "source01", "name": "Source 01", "manifest": "source01.json", "videos": "/data/resource01"},
    {"id": "source02", "name": "Source 02", "manifest": "source02.json", "videos": "/data/resource02"},
    {"id": "source03", "name": "Source 03", "manifest": "source03.json", "videos": "/data/resource03"}
  ],
  "normalization": {},
  "sampling": "one_per_signer",
  "batch_size": 20
}
```

Resource IDs namespace records and classes: `source02::clip01` cannot collide with `source03::clip01`. Speaker IDs are local too. Multiple resources appear as additional resource/class rows, even when their class strings are identical.

Paths resolve relative to the project file unless absolute. Media must already be accessible as files: the app does not mount archives, download datasets or request storage permissions. Media symlinks resolving outside their configured root are refused; configure the actual accessible root. Outputs must be disjoint from source media roots.

## Exact matching and normalization

`normalization: {}` compares labels exactly as supplied. Enable only the transforms justified for your resources:

```json
{"unicode": "NFC", "casefold": true, "diacritics": false, "separators": true, "strip": true, "variant_suffixes": []}
```

`unicode`: `none` (default), `NFC` or `NFKC`. Other switches default false. Separator normalization joins Unicode letter/digit tokens with underscores. Optional `variant_suffixes`, for example `["_2"]`, folds reference lookup keys into base families while retaining each candidate class separately. It is opt-in, not a universal sign-language rule.

All source alternatives contribute candidates. The catalog records normalization, input hashes and original labels. Inspect candidate changes before using a new configuration. Build to a new catalog and a new decisions directory after changing candidates; old video numbers cannot be silently reused.

```bash
python3 catalog.py --project /path/project.json --output /path/catalog.json
```

The builder refuses an existing output. A source with no candidates remains available for no-match/uncertain review. A reference candidate is a search aid, never proof of sign identity.

## Server file

```json
{
  "project": "project.json",
  "catalog": "catalog.json",
  "cache_dir": "cache",
  "decisions_dir": "decisions",
  "port": 8787,
  "ffmpeg": "ffmpeg",
  "ffprobe": "ffprobe"
}
```

These paths resolve relative to the server file. FFmpeg/ffprobe are executable names or absolute paths; any required library paths/modules are your deployment's responsibility. `--check` verifies hashes, exact media paths and executable availability and creates output directories, but does not encode videos or prove browser playback.

For shared raw annotation access, set `annotation_file_mode` to `"0660"` in the server file. Default `"0600"` is owner-only; `"0640"` permits group reading. This controls newly saved current/history JSON files, not existing files or directory ACLs. Administrators must arrange appropriate shared directory ownership/inheritance.

## Dictionary-like reference resources

A reference dictionary can preserve several alternatives without duplicating a recording:

```json
{"id": "clip01", "file": "clip01.mp4", "class_id": "entry01", "labels": ["alpha", "alternative"], "speaker": "A"}
```

Both exact alternatives retrieve the same resource-qualified class `source02::entry01`; the actual reference video occurs once in that group. Other recordings of the supplied class can share `class_id`. Different variants/senses should receive distinct supplied class IDs if you want separate rows. The app never infers that equal translations establish one signed-form class. This permits a dictionary resource to be a source in one project and a reference in another.

## Shared playback cache

`cache_file_mode` controls newly published MP4 playback files and their JSON audit
files: `"0600"` (default, owner-only), `"0640"` (group read) or `"0660"` (group
read/write). Set `"0660"` when trusted collaborators take turns running the
service. Directory traversal, group ownership and inherited ACLs must also permit
access; sharing the cache directory alone does not share owner-only files inside.
The setting takes effect after restarting the server and does not change existing
files. Existing cache files must be repaired by their owner/administrator, limited
to the configured cache. Never broaden original-media or private-key permissions.
