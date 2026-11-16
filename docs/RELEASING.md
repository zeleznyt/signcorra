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
