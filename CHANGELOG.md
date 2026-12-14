# Changelog

## 0.3.9

- Return keyboard focus to Simple review after using navigation controls.

## 0.3.8

- Keep import actions and feedback visible, with a bulk choice for imported decisions and a close button.

## 0.3.7

- Move Save now to the Simple mode summary row.

## 0.3.6

- Show the batch and sample identifiers below the Simple mode controls.

## 0.3.5

- Add **Save now** to Simple mode for immediate saving without changing comparisons.

## 0.3.4

- Recover unsent expert comments without restarting when a save fails.
- Jump to any numbered comparison in Simple mode.

## 0.3.3

- Clear returns shown references to undecided. Selected No buttons appear red.
- Space plays or pauses both videos in Simple mode.

## 0.3.2

- Compact the video buttons and color the Match all and No match group actions.

## 0.3.1

- Add **Reject all shown signers** to each reference group in Advanced review.
- Keep video buttons the same width when review status symbols appear.

## 0.3.0 — stable desktop release

- Keep the remote batch selector neutral so it does not tint other batches.
- Release the desktop app with offline projects, remote SSH review, Simple and Advanced modes, progress recovery, and resume.

## 0.3.0-beta.15 — remote navigation and resume

- Process rapid comparison navigation in order and reuse the loaded batch.
- Flush the current remote review position before leaving the workspace.

## 0.3.0-beta.14 — connection cues and responsive mode changes

- Name the Connect button and explain the required annotator name beside it.
- Name connection removals and show a red error summary at the top of setup.
- Make existing-key selection explicit and explain that an SSH agent is optional.
- Switch remote presentation modes immediately without waiting for autosave or
  preference queues; reviewer changes and disconnect retain save guards.
- Skip duplicate remote preference writes.

## 0.3.0-beta.13 — clearer connection setup

- Save remote setup separately from connecting with annotator name and mode.
- Remove personal connection shortcuts without deleting annotations or keys.
- Guide rejected SSH identities to key setup; show empty-key feedback beside Find.
- Clean failed attempts and hide Cancel when no connection attempt is pending.
- Explain Show public key, name clipboard actions explicitly, make file export optional.
- Explicitly paint unfinished items white, avoiding inherited batch colors.

## 0.3.0-beta.12 — SSH onboarding overlays

- Keep remote setup and instructions in modal overlays in the main app tab.
- Add Direct SSH for ordinary servers, including password-only when permitted;
  retain the key-based private cluster bridge as an advanced connection option.
- Inspect/reuse Native or WSL public identities, create keys without overwriting,
  copy/export public keys and explicitly enroll using existing remote permissions.
- Retain bounded SSH error details in setup when the console exits.
- Print connection-file paths before foreground/scheduler launches.
- Restore arrow navigation after mode changes and align remote Simple videos.

## 0.3.0-beta.11 — remote mode parity and quick shutdown

- Show annotator and Simple/Advanced selection for remote projects, both at welcome
  and in the shared header; preserve name, mode, comparison and playback settings.
- Share compact Advanced layout with local projects. Remote Simple presents one
  comparison with YES/NO, source context and comments; retain original references.
- Use Projects to save, disconnect a remote tunnel and return to project selection.
- Support per-reference comments in data-service validation, history and merging;
  explicitly gate editing on older services without that capability.
- Reduce last-tab shutdown grace to 0.5 seconds; finish active writes without
  adding polling during annotation.


## 0.3.0-beta.10 — local interface, remote data

- Serve remote matching UI from the desktop and stream only pinned JSON/video
  routes through SSH; preserve shared save validation/history/conflict handling.
- Store per-connection personal settings and redundant unsent drafts locally;
  flush before disconnect and protect reconnects from stale-session writes.
- Add in-app remote setup instructions and a hashed, source-only data-service ZIP
  with generic manual/PBS/Slurm guides. Existing compatible servers need no restart
  for the local UI; switching their job to data-only mode is a separate rollout.


## 0.3.0-beta.9 — resumable remote projects

- List saved remote deployments beside local projects on the welcome screen.
- Restore the last selected remote connection and resume with saved nonsecret
  settings; update opening dates only after verified remote readiness.
- Clarify that connection-file paths refer to the remote Linux server.
- Check local API transport, a slow picker and remote resume in Chrome and Firefox.


## 0.3.0-beta.8 — project selection, playback and remote pilot

- Record last-opened dates only when review starts; selecting a project preserves
  its date/order and highlights its name without a Current prefix.
- Keep decision markers beside their text and combine Resume/Pause in both modes.
- Use generic launch wording on the closed screen.
- Add saved nonsecret remote profiles, native/WSL SSH console authentication and
  a separate-origin workspace for existing running shared servers. Own and clean
  up only the local tunnel; preserve native unsaved-work leave warnings.
- Include a native Windows console helper. Automated SSH checks use fixtures;
  real user authentication and WSL networking remain manual pilot checks.


## 0.3.0-beta.3 — welcome and shared matching workspace

- Launch to a welcome screen with project selection, annotator name and mode.
- Reuse the original matching page for Advanced; both modes write the same
  pair records and preserve comments, attribution and revision history.
- Pin embedded API/media requests to the immutable project identity; preserve
  original reference numbers while hiding unavailable, unassigned recordings.
- Flush Advanced work before mode/project changes, export or exit. A failed
  save keeps its page available for recovery.
- Validate a grouped source edit fully before one durable revision.


## 0.3.0-beta.2 — desktop pilot fixes

- Advanced review displays the source once and assigned reference cards grouped
  by label, with individual answers/comments shared with Simple mode.
- Save & exit flushes pending comments, stops media and replaces the interactive
  workspace with a closed screen.
- Open project folder presents a foreground native picker with visible status;
  both outer package and inner project folders are accepted.
- Lock failures explain filesystem limitations as well as an existing writer.


## 0.3.0 — portable review development

- Add an offline YES/NO/comment workspace with Simple/Advanced views, independent
  recent projects, per-project settings, autosave/history and explicit draft recovery.
- Build native SignCorra.exe and Linux runtimes with source snapshots and the logo.
- Export pair-scoped yellow-reference assignments with deduplicated prepared media.
- Preview/import returned expert results without replacing unrelated decisions;
  retain expert attribution/comments separately and protect them in stale-tab merges.
- Run platform checks and native build smoke tests in clean CI.

- Show the approved logo beside the app name and version in the header.

- Display the approved logo in the README and serve the same PNG as a tab icon.

- Dismiss warning overlays immediately on an outside click without blocking the
  underlying action or clearing persistent save-error status.

- Preserve the selected playback speed when opening/preloading a new clip and
  starting playback, by synchronizing current and default media rates.

- Automatically tick/clear existing selection-based outcome and issue checkboxes;
  preserve manual expert issues and explicit no-match confirmation.

- Present overall progress as color-underlined counts for annotated/total, matched,
  flagged, rejected and missing; green tilde clips count as matched.

- Keep reviewed source clips green when any reference fully matches; use `~`
  for matched subsets or unresolved issues while preserving expert-review requirements separately.

- Treat a confirmed subset of matching signer videos as a completed outcome,
  separate from per-video partial matches and expert-review flags; interpret
  legacy snapshots consistently in UI, JSON responses and CSV exports.

- Show total annotated, flagged and remaining source videos across all batches.

- Show a prominent reference-version/video count and compact annotation guidance.

- Give each project/service owner a stable SSH trust alias in Linux/WSL and
  PowerShell connectors, avoiding collisions when allocated nodes are reused.
- Add explicit playback/audit cache file modes for shared service ownership.
  Existing owner-only cache files require an owner/admin permission repair.

## 0.2.1 — 2026-11-16

Initial public-source release prepared for publication.

- Generic resource manifests, exact candidate lookup and explicit normalization.
- Multiple reference resources and preserved alternative labels.
- Per-video full/partial matching, signer sampling and playback controls.
- Shared autosave with clip-level merging, durable history and explicit conflict recovery.
- JSON backup import, preview and manual resolution.
- Provenance-bearing CSV export with catalog checks and complete-file publication.
- Local hosting and remote SSH access with Linux/WSL and PowerShell clients.
- Synthetic demo, regression tests and deployment/reproducibility guides.

Earlier working versions were used during development. This release includes
no research data, annotation results or deployment configuration.
