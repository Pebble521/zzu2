# graphical-abstract — 单页科研图形摘要 Skill

An Agent skill for **single-page scientific graphical abstracts** — research
question, method, core results and conclusion compressed into one page with a
fixed reading order — where the figure must be _scientifically correct_ and
_traceable_, not just pretty: right four-section structure, right entities,
right arrow directions, right value→visual-channel encoding, every element
recoverable to a verbatim source sentence, and a genuinely editable SVG as the
master source.

Generic image generation fails on exactly these axes: a "mechanism" turned into
a decorative infographic, inhibition drawn as activation, upstream/downstream
reversed, values that exist nowhere in the source, a legend that disagrees with
the data table, bitmap-only output. This skill makes those failures
structurally hard to ship:

* **Material parsing first** — `parse_sources.py` turns PDF/text/data materials
  into a locator-indexed inventory (sha256, per-page text, figure/table
  captions) so quotes are verbatim and page-anchored.
* **Contract-shaped floor deliverable** — Step 1 writes `result.json` with every
  `output_contract` field mirrored and explicit nulls + reasons; `check_result.py`
  validates the final result against the case contract (exit 0 required).
* **Panel→keypoint mapping** — the Q/M/R/C four sections are first-class model
  objects; `keypoints` (must be on the figure) and `caption_only` (must be in the
  caption) are separated, and the verifier fails if a caption-only point leaks
  onto the figure.
* **Evidence-first extraction** — nothing is drawn that is not in the model, and
  every keypoint/entity/relation/data-entry carries a verbatim quote + locator.
  A relation without a quote is refused by the tooling.
* **Zero-baseline data encoding** — values map to colour / bar length / area with
  a true-zero (or declared) baseline; `verify_abstract.py` reads the rendered
  magnitude back and checks it is monotonic with the source value, so a larger
  value can never draw a shorter bar.
* **Read-back verification** — panel coverage, keypoint/caption separation,
  entity/relation coverage, marker semantics (bar=inhibit, triangle=activate),
  the _geometric_ direction of each arrow, and data-magnitude monotonicity.
* **Source-preserving edits** — `edit_svg.py` patches addressed elements in place
  and proves untouched elements are unchanged; meaning-flipping edits are refused
  by design.
* **Layered, traceable SVG** — every `panel-*` / `kp-*` / `node-*` / `edge-*` /
  `enc-*` / `ann-*` group carries `data-evidence-quote/-locator/-source`; the SVG
  is the master source for 300-dpi PNG and vector PDF export with compliance
  checks and backend fallback.

## Layout

```
SKILL.md                      # agent-facing workflow (start here)
README.md                     # this file
scripts/
  parse_sources.py            # materials -> locator-indexed inventory
  init_result.py              # contract-shaped result.json scaffold
  model_check.py              # pre-render validation (graph + panels + encodings)
  make_abstract.py            # model.json -> layered paneled SVG
  verify_abstract.py          # SVG read-back verification (coverage/semantics/geometry/data)
  edit_svg.py                 # source-preserving local edits with preservation proof
  export_svg.py               # PNG/PDF export, backend fallback, compliance checks
  check_result.py             # result.json vs. case output_contract validation
  legend_check.py             # data table vs. legend item-by-item mapping
symbols/symbols.json          # machine-readable semantic symbol + data-channel grammar
references/
  model-schema.md             # model.json schema + finding codes
  symbol-conventions.md       # drawing grammar + data channels + failure modes prevented
  output-schema.md            # result.json shapes + default contract
  panel-playbooks.md          # Q/M/R/C extraction playbooks + failure modes
  export-compliance.md        # journal-grade export checklist
examples/                     # illustrative example (CC-style, quoted, NOT a formal case)
GITHUB_URL.txt
```

## Requirements

* Python 3.9+ (standard library only for the core chain: parse/check/render/verify/edit).
* For export, ONE of: `cairosvg` (with a working cairo), Microsoft Edge or Google
  Chrome (headless, auto-detected at standard paths), or Pillow + matplotlib (a
  built-in fallback rasteriser). Every backend failure is recorded, never skipped.
* No network access needed. No installation step: run the scripts in place.

## Quick start (2 minutes)

```
python scripts/model_check.py examples/wnt-abstract/model.json
python scripts/make_abstract.py examples/wnt-abstract/model.json -o fig.svg
python scripts/verify_abstract.py examples/wnt-abstract/model.json fig.svg
python scripts/export_svg.py fig.svg -o exports --pdf
```

Open `exports/fig_300dpi.png` and `fig.svg` (any text editor or Inkscape: everything
is real text and real shapes). See `examples/README.md` for the full example
documentation.

To draw your own abstract: write a `model.json` (schema in
`references/model-schema.md`) from your source text — panels with keypoints,
entities and relations, and value→channel encodings, each with a verbatim quote —
then run the four commands above. `SKILL.md` documents the agent workflow around
the same scripts, including ambiguity, unknown directions and edit requests.

## Limitations

* The four-section reading order is fixed (Q→M→R→C); reordering is allowed only
  with a recorded reason.
* Panel layout is deterministic top-to-bottom; very dense panels (many entities
  or long keypoints) simply make the canvas taller — nothing is clipped.
* Colour is decorative grouping only; edge semantics live on line style and
  markers, and data magnitudes live on bar length / circle area, so grayscale
  printing loses nothing.
* Statistical computation and method selection are out of scope; only the
  data→legend and value→channel mapping are in scope (`legend_check.py`).
* The stdlib PDF fallback transliterates non-WinAnsi glyphs (β→beta, →→->); the
  SVG master keeps the correct glyphs and the report states the limitation.

## Maintenance

Version stamps live in each script's docstring and in `symbols/symbols.json`
(`version`). The symbol library is the single point to change when adding a
relation type or data channel: add the entry, its line/marker/primitive mapping
and legend text — renderer, verifier, editor and legend all read from it.
