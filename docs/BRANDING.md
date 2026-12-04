# SignCorra logo brief

Status: proposed direction, not a finished logo or an installed favicon. This
brief is suitable for a designer or an image-generation chatbot. No logo assets
have been generated or added to the app yet.

## Name and purpose

**SignCorra** is the short name. **Sign Correspondence Annotation Tool** is the
long name. Use the exact capitalization SignCorra in a wordmark. The long name
belongs in documentation, not inside a tiny icon.

SignCorra helps people compare sign-language video resources, especially
resources with dictionary-like entries. Reviewers inspect one source clip and
candidate reference recordings, often from several signers or resources. They
record exact full matches, partial correspondences, clear nonmatches and issues
for discussion. Written labels and optional normalization help retrieve
candidates; matching text does not establish that the signed forms correspond.

## Different ways to understand the app

| Perspective | Factual description | Useful visual association |
|---|---|---|
| Interface | A source video beside rows of comparison videos, with individual choices | Two video frames, a comparison window |
| Linguistic | Relating visible signed forms while preserving variants and alternative labels | Connection with room for difference |
| Data | Mapping exact recordings across independent resource namespaces | A bridge, linked nodes, correspondence |
| Research | Recording inspectable evidence and provenance for later analysis | Clarity, structure, traceability |
| Human | Reviewers make judgements; experts discuss unresolved correspondence | Attention, dialogue, considered decisions |
| Collaboration | Several people contribute to shared progress and resolve conflicting edits | A shared connection, coordinated work |
| Low-resource research | Helping examine and relate separately collected resources | Bringing isolated collections together |
| Abstract | Finding relationships without flattening distinctions | Two distinct forms joined by one deliberate link |

The logo should suggest a comparison/annotation workbench. Avoid implying
that the app automatically recognizes, translates or certifies sign language.
A connection is the central metaphor; uncertainty is a normal part of the work.

## Recommended concept: connected frames

Create a compact emblem from **two rounded video-frame shapes joined by a short
shared stroke or bridge**. The silhouettes should remain distinct and balanced;
the connection should read as intentional. A subtle C-like curve may emerge from
the geometry, but it is optional. Do not force tiny initials into the symbol.

The mark should feel calm, precise and approachable: useful scientific software
with a clear visual identity. It should work in a README, a browser tab, a paper
software figure or a presentation without depending on a particular dataset.

Suggested palette:

| Role | Color |
|---|---|
| Main ink | Deep teal `#163E4E` |
| Accent | Lighter teal `#68B9C9` |
| Alternate | Single-color dark, or white on a dark background |

Colors are a starting point, not a requirement. Shape must carry the identity
without color. Green/yellow/red in the app already describe annotation outcomes;
the emblem need not reproduce that status legend.

## Sizes and delivery

| Deliverable | Specification |
|---|---|
| Master symbol | Square **1024 × 1024 px**, transparent PNG; genuine vector SVG if available |
| Favicon exports | **16 × 16**, **32 × 32**, **48 × 48 px** PNG; optional ICO containing those sizes |
| Larger app icon | **180 × 180** and **192 × 192 px** PNG derived from the same symbol if needed |
| README lockup | Horizontal **2048 × 512 px**, transparent PNG; genuine vector SVG if available |
| README display | Approximately **512 × 128 px**, retaining sharp edges when enlarged |
| Variants | Full-color, single dark color, and white/reversed symbol |

Keep roughly 10% clear padding around the standalone symbol. At 32 px, essential
strokes should be at least about 2 px thick; important gaps must remain open at
16 px. Give the tiny favicon an optically simplified version if necessary,
while preserving the recognizable silhouette. Never shrink the full wordmark
into a favicon.

For the README lockup, place the emblem to the left of the word **SignCorra**.
Use a clean, legible sans-serif wordmark. The 4:1 canvas is a target composition;
keep enough clear space around the name. The emblem must be the same design as
the standalone symbol, rather than a new illustration.

If the generator produces raster images only, request PNG. A PNG embedded inside
an SVG is not a scalable vector master. Keep the approved high-resolution PNG;
a designer can redraw the geometry as vectors afterward. Inspect the result at
actual 16/32 px sizes before choosing the final version.

## Copyable generation prompt

> Design a simple, distinctive logo for **SignCorra**, short for **Sign
> Correspondence Annotation Tool**. It is a human-driven research web app for
> comparing sign-language videos from dictionary-like resources and annotating
> exact correspondences between recordings. Reviewers compare a source clip with
> reference clips from different signers or collections, select full or partial
> matches, and preserve unresolved cases for expert discussion. Think of it as a
> visual comparison workbench and a bridge between independent resources: finding
> connection while preserving meaningful differences. It is not an automatic
> translation or recognition system.
>
> Use a minimal geometric emblem: **two distinct rounded video-frame shapes
> connected by a short shared bridge/stroke**. Make the connection unmistakable,
> the silhouette compact, and the negative spaces generous. A subtle C-like curve
> is welcome only if it arises naturally. Aim for calm, precise, approachable
> scientific software. Use deep teal **#163E4E**, optionally accented with lighter
> teal **#68B9C9**. The shape must also work in one color.
>
> Create the emblem alone on a **1024 × 1024 px transparent background**. Design it
> specifically to remain recognizable at **16 × 16 px** and **32 × 32 px**: bold
> shapes, no hairlines, no small interior details, no text inside the symbol.
> Avoid detailed hands, realistic imagery, gradients, shadows and decorative
> textures. Do not use a checkmark as the central identity; the tool records
> correspondence and uncertainty rather than certifying every match.
>
> Then use **the identical emblem** to create a horizontal README logo on a
> **2048 × 512 px transparent canvas**, with the emblem on the left and the exact
> word **SignCorra** in a clean, readable sans-serif wordmark on the right. It
> should look balanced when displayed at approximately **512 × 128 px**. Keep the
> long application name out of the logo. Supply separate standalone-symbol and
> wordmark files, not a presentation sheet containing several mockups. Also
> provide a monochrome version. Export PNG, plus true vector SVG if supported.
>
> After the design is approved, export favicon versions at **16 × 16, 32 × 32 and
> 48 × 48 px**. Preserve the same identity, simplifying the smallest version if
> needed. Show an actual-size small preview so legibility can be judged.

## After a design is approved

Add approved generic assets under a dedicated source directory such as
`assets/branding/`, record the generation source and the asset usage terms, and
wire the symbol into the HTML favicon and README. The current server explicitly
allows only selected static routes; adding a file alone does not make it an
HTTP-served favicon. Add the asset route deliberately and verify its MIME type,
light/dark visibility, actual-size legibility and README rendering.
