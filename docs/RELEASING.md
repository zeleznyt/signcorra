# Release preparation

Release preparation is explicit; setup and the app never create a remote repository.

Before publication:

- Confirm authorship and copyright wording for each release. The initial owner-approved release uses collective contributor credit; detailed authorship and the paper citation may be added later. Never invent personal names or paper metadata.
- Add the approved paper reference/DOI to `CITATION.cff` when available. MIT requires retaining its notice, not an academic citation; the citation is requested separately.
- Run Python/JavaScript tests and local/remote browser smoke checks. Record software versions with the private review evidence.
- Inspect source and complete Git history for actual resource names, data, usernames, paths, hostnames, hardware identifiers, private keys, logs and annotation results.
- Ship synthetic examples only. Actual configuration, manifests, results, audits and research chronology remain outside this tree.
- Freeze a software tag/archive and checksums. Retain the case study's input/catalog/software versions privately for the paper.
- Create or publish a repository only with explicit project-owner authorization.

The paper can describe its real evaluation resources and review protocol separately. A generic tool release must not silently replace or erase the case study's retrospective chronology, original results or reviewer decisions.

When changing `VERSION`, also update the version fallback beside SignCorra in
`viewer.html`. The catalog API reports `VERSION` to the browser; the fallback
keeps the version visible while an older shared server is still running.


## Desktop preview checks

The desktop CI matrix runs the Python/JavaScript suite on Windows and Linux,
builds native onedir runtimes, and checks startup, authenticated loopback access,
save, final export and resume in a path containing spaces and Unicode. These are
API smoke checks, not a claim that real browser decoding or native dialogs have
been exercised. Before expert use, check on Windows 10/11: logo, folder selection,
video playback at changed speed, YES/NO plus comments, switch mode/project, close
and resume, final JSON export and coordinator import. Use synthetic media first.

Publish preview artifacts from the exact checked commit. Keep previous software
tags and preserve private project backups/catalogs separately; rolling code back
must never roll annotation data back. Preview development is isolated from an
active shared deployment until an explicit, safe deployment switch.

Desktop validation also covers real browser tab close/refresh, multiple tabs,
short-grace reopening, native process exit/relaunch, and disk-backed unsent draft
recovery after a changed loopback port. See `scripts/smoke_lifetime.py`.

`scripts/smoke_expert_roundtrip.py` tests the coordinator → native expert →
partial export/restore → final expert return/import chain on both native targets.
Only synthetic media and decisions are used in automated public checks.
