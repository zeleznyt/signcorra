# Evidence export and reproducibility

The authoritative evidence is the saved JSON plus its frozen catalog. CSV is a
convenient analysis view; it cannot be imported as a batch backup and is not a
replacement for history. Keep real exports outside the public source tree.

## Export current saved decisions

```bash
python3 scripts/export_decisions.py \
  --decisions /workspace/annotations/current \
  --catalog /workspace/deployment/catalog.json \
  --output /workspace/exports/review.csv
```

Create the output parent directory first. The command refuses an existing output,
empty/missing input, mixed catalog hashes and duplicate batch snapshots. It
validates all inputs before publishing the completed UTF-8 CSV. `--catalog` is
optional but recommended: it checks the exact frozen catalog's byte hash.
History and recovery subdirectories are not exported as duplicate decisions.

Only reviewed items are included by default. Add `--include-drafts` for saved
unfinished evidence. Unsaved browser edits are not accessible to this command;
save or recover them through the app first. An otherwise valid collection with
no reviewed items produces a header-only CSV.

Each reference judgement is one row. An item with no reference judgements gets a
`no_reference` row to retain its coverage; this value alone does not mean that a
reviewer declared no match. Check `reviewed` and `flags` as well.

| Columns | Interpretation |
|---|---|
| `batch`, `source_id`, `reference_id` | Exact frozen identities, with resource namespaces |
| `reference_resource`, `reference_group`, `reference_speaker` | Resource, class and resource-local speaker metadata |
| `judgement` | `match`, `partial_match`, `not_matched`, `unreviewed`, or the `no_reference` placeholder |
| `reviewed`, `reviewer`, `reviewed_at` | Completion and per-item attribution, not authenticated identity |
| `flags`, `notes`, `needs_adjudication` | Issue context and indication for later discussion |
| `confirmed_outcomes` | `some_signers_match` when selected recordings match and other signer recordings do not |
| `source_labels_json`, `matching_mode` | Original alternatives and whole-item versus legacy per-equivalent mode |
| `reference_scope`, `reference_displayed` | Sampling scope and whether this exact reference was displayed |
| `catalog_sha256`, `revision`, `snapshot_sha256` | Frozen catalog, batch revision and exact input JSON hash |
| `exporter_version` | Software version used to produce this CSV, not necessarily the historical annotation version |

CSV quoting preserves commas, line breaks and Unicode. `source_labels_json` is a
JSON array inside a CSV cell. Flags are joined with semicolons. Boolean values are
`True`/`False`; an absent reference has blank reference metadata.

Full and partial evidence remain separate. Hidden, unselected repetitions have no
rows and cannot be counted as rejected. Whole-item matches do not establish a
separate correspondence for each original alternative. Legacy per-equivalent
associations remain available in the JSON; CSV intentionally summarizes reference
judgements rather than duplicating synonym associations.

## Freeze an analysis or paper result

A running server saves batches separately. An export reads individually consistent
snapshots, but does not establish one instant across all batches. Agree a pause in
editing, ensure both reviewers have saved or recovered their work, and copy the
current snapshots into a separate analysis directory before exporting. Record the
cutoff and any unresolved drafts/conflicts; do not alter the active annotations.

Retain privately:

- The exact source release/archive and checksum, app version and runtime versions.
- Frozen catalog, project, manifests and adapter code, including normalization and sampling settings.
- Media identifiers and input checksums where available; source rights/access conditions.
- The copied current JSON, revision history, recovery records and their checksums.
- Export command, resulting CSV checksum, review protocol and adjudication decisions.

Catalog provenance hashes project/manifests, not every original media byte. Cache
audits hash files converted for playback; they are not a complete dataset checksum
inventory. Use a separate inventory if byte-level dataset reproducibility is needed.

Do not edit exported partial matches into full matches without a separately
recorded expert decision. Software evidence export does not define benchmark
acceptance, scoring, complete lexical coverage or a blinded review protocol.


The legacy raw marker `partial_group` is exported as confirmed outcome
`some_signers_match`, rather than an issue flag. It does not alone set
`needs_adjudication`. Per-video partial matches and other issue flags still do.
The exporter applies the current outcome interpretation even to older snapshots
with stale cached `needs_adjudication` fields; their bytes/hash, choices, reviewer
and history remain untouched. Freeze the exporter commit with research results
because a policy change can change derived counts without changing raw evidence.
