# Annotating

1. Open the app and enter **your own reviewer name**. The browser remembers it across batches and reloads; it is never inferred from another reviewer's saved file.
2. Open a source clip through batch navigation or **Search**. Search covers original alternatives, reference classes and IDs across all batches, ignoring diacritics for search only. Candidate matching uses the project's separately frozen normalization settings.
3. All displayed videos load automatically **paused**. Wait for the readiness count. **Play all from start** prepares time zero before starting; synchronization is approximate, not frame-locked. Reset, pause, loop and speed controls apply across the page.
4. Original source alternatives appear together beside one source video. Reference resources/classes have separate rows. Select individual recordings, not just label strings.
5. Use the two per-video buttons below. Selection is saved automatically as a draft.
6. Choose any item-level flags needed, add notes and **Mark reviewed**. Check **Saved on server** before closing or refreshing.

| Choice | Color | Meaning |
|---|---|---|
| Match | Green | Reviewer accepts this exact video's correspondence |
| Partial match | Yellow | Possible/variant correspondence needing later expert discussion |
| Click an active button again | Red | Clear that correspondence |
| Untouched video | Neutral until item completion | No individual positive choice |

Match and partial match are mutually exclusive. A partial match is not converted into a full match, a numerical score or a label correction. Once an item is reviewed, unselected displayed references are recorded as not matched. Hidden repetitions are not implicitly reviewed. Item flags do not override per-video selections.

A sampled view uses the first stable catalog recording for each resource/class/speaker. It represents those actual videos only, not every recording by that signer. Missing signer metadata is labelled `unknown` and does not establish a known signer identity.

## Completion and warnings

- With no full or partial choices, select **No matching videos**, **Uncertain** or **Video unusable**.
- Full matches spanning several classes require the multiple-label flag.
- When some displayed signer videos match and others clearly do not, confirm **Some signer videos match; others do not** under **Confirmed outcome**. This is a completed match outcome, not an expert-review flag. It remains distinct from an individual **Partial match**.
- Partial-only review can be completed; it remains flagged for adjudication.
- Changing evidence after completion returns the item to draft.

Warnings appear over the page, permit underlying interaction and can be closed with × or by clicking outside the message. Outside clicks continue to the app. Short messages fade after 1.5 seconds; longer messages stay for an estimated reading time (up to 30 seconds). Save failures also remain visible in the status line; dismissing a warning does not save pending edits.

## Progress and collaboration

The top summary counts saved source videos across **all batches** by their displayed
color: **Annotated / total**, **Matched** (green, including `~`), **Flagged** (yellow),
**Rejected** (red), and **Missing** (gray, including unfinished drafts). Annotated
is matched + flagged + rejected; those three plus missing equal the total.
Colored lines appear beneath the numbers. Here Flagged means the yellow category,
not every case needing expert review: a green `~` may still have unresolved issues.
Counts update after loading batches and saving. Refresh to fetch other reviewers’
latest progress.

Clip/search colors: green when a reviewed clip has any full match, red rejected, yellow when unresolved without a full match, neutral unfinished. Green `~` indicates a matched subset or a match with review issues; green `✓` indicates a straightforward match. The overall color counts put every green `~` clip under Matched. Expert-review requirements remain recorded separately in the evidence and exports. Batch buttons show numbers only: green means every item is reviewed, orange-amber means some are reviewed, neutral means none are reviewed. A completed batch may contain any mix of outcomes. Batch progress uses saved state; drafts are not completion.

Use distinct reviewer names. Different clips, including clips in the same batch, can be edited concurrently: autosave sends only changed clips and merges them against their original saved revisions. A conflict on one clip does not stop saving independent clips. Reviewer text is attribution, not an authenticated identity.

The persistent badge distinguishes **Saving**, **Saved**, **Unsaved** and **Conflict**. A draft selection is saved even before Mark reviewed; only completion counts require that button. Transient network failures retry with a bounded backoff. Validation problems need correcting, and same-clip conflicts need resolution; neither is hidden as a successful save.

### Restore a backup or pending draft

1. Choose **Import batch backup**, select the downloaded JSON, and enter your own reviewer name. Existing saved and pending JSON backups are supported; CSV is an evidence export, not an import format.
2. The app validates catalog/batch/video IDs and preserves the original upload on the server before displaying a preview. It does not change annotations yet.
3. Inspect the original, current server and backup choices. Independent changes are ready to restore; unchanged backup entries cannot overwrite a newer saved decision.
4. For a conflicting clip, choose **Keep current server**, **Use backup**, **Resolve video choices manually**, or **Defer**. Manual resolution provides individual full/partial/not-matched choices, flags and notes.
5. Click **Apply reviewed choices**. The app rechecks the saved revision, writes a new revision and retains prior history. A stale preview must be refreshed and reviewed again.
6. Manual combinations return to draft and must be reviewed again. Unchanged restored reviews retain their original reviewer attribution. Importing does not turn partial matches into accepted matches.

If the original revision is unavailable, differing choices require an explicit decision. There is no last-writer-wins or automatic union of positive matches. Deferred cases remain available under **Recover drafts**; original uploads are retained even after restoration. Uploading/applying the same already-restored evidence does not duplicate it.

### Live save conflicts and browser recovery

When another reviewer changes the **same clip**, autosave keeps the saved version, stages your conflicting submission on the server, and retains your local draft. Use **Recover drafts → Review current pending edits / clip conflicts** to open the same comparison workflow. Other clips remain editable and save normally. If you change local evidence after opening a preview, refresh the preview before applying it.

Pending changes are checkpointed in browser storage. After a refresh, **Recover drafts** offers those snapshots; a new editing session cannot overwrite an older unsaved checkpoint. Older browser snapshots may already be saved, so the preview checks their differences rather than blindly restoring them. Browser storage can be unavailable or cleared; downloaded backups and server-staged conflicts provide additional recovery routes. The save badge reports unavailable browser checkpoints.

Do not refresh a page with unsaved work merely to remove a warning. Download a pending backup or use recovery first. Closing the overlay does not save or resolve the conflict. Tabs still running an older app version use stricter batch-wide revision protection; preserve pending work, then refresh to use clip-level merging.

## Saving, backups and exports

`decisions/0001.json` is the current batch snapshot. `decisions/history/0001/` retains each saved revision. Back up the complete decisions directory, including history and recovery uploads/previews. Normal resume reads the server; **Download batch backup (JSON)** is an optional local annotations-only copy, without videos. Restore is explicit and previewed; no downloaded file silently replaces shared decisions.

A dropped tunnel does not stop the server. Keep the page open, reconnect on the same local port and use **Save now**. Download a pending backup before closing a page with unsaved work. Saved data survives a job restart only when its directory is persistent.

For a reviewed-only evidence table:

```bash
python3 scripts/export_decisions.py --decisions /path/to/decisions --output review.csv
```

`--include-drafts` adds unfinished items. Export does not change source labels or define benchmark scores. Spreadsheet applications may interpret arbitrary notes as formulas; import CSV fields as text.

## Export for analysis

The in-app JSON download is a restorable batch backup. For a multi-batch CSV
analysis view, use the separate [export guide](EXPORTS.md). CSV preserves full
and partial judgements but cannot replace the JSON backups or revision history.


## Confirmed signer-specific correspondence

**Some signer videos match; others do not** records a confident selection of exact
matching recordings. Once reviewed it is green and does not require expert review
on its own. Only selected full-match recordings remain positive; unselected
recordings remain not matched. A per-video **Partial match** still requires expert
discussion, even if this confirmed outcome is selected too.

Existing saved `partial_group` markers receive this interpretation automatically;
there is no need to reannotate them. Raw markers and revision history are retained.
No rejected recording is promoted to a match, and class membership or benchmark
scoring is not automatically changed by this outcome.


Selection-based checkboxes update automatically when you choose videos:
**Some signer videos match; others do not** and **Several reference labels match**.
The categories are unchanged, and manual uncertainty, unusable and other issues
are preserved. Selecting a positive full/partial match clears a conflicting
no-match choice; an empty selection never creates a negative outcome automatically.
**No matching videos** remains explicit. Mark reviewed confirms completion and
also synchronizes the selection-based checkboxes. All unresolved issue flags and
per-video partial matches require expert review, including those on green `~`
items; the top color counts do not represent the complete expert queue.
