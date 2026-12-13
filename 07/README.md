# academic-ppt-editing

An Agent skill for **paper → academic slide deck**: main-line extraction, one
page-level claim per slide, figure/table evidence mapping, template-faithful
editable PPTX, separated speaker notes, and rendered PDF/PNG previews — where
the deck must be _scientifically faithful and reviewer-verifiable_, not just
pretty.

It exists because generic slide generation fails on exactly these axes: the
abstract/paragraphs pasted in order (main line lost), figure numbers cited that
don't exist in the paper, schematics presented as experimental data, numbers
and units rewritten in transit, long sentences overflowing narrow boxes or
auto-shrunk to illegibility, template title/footer/colours overwritten, and
notes either missing or just repeating the slide text. This skill makes those
failures structurally hard to ship:

- **Material parsing first** — `parse_sources.py` turns PDF/text/CSV/PPTX into a
  locator-indexed inventory (sha256, per-page text, figure/table captions,
  formulas), so every quote is verbatim and page-anchored.
- **Contract-shaped floor deliverable** — `init_result.py` writes a result.json
  with every `output_contract` field present (mirrored from case.json) and
  explicit nulls + reasons; `check_result.py` validates the final result.json
  (exit 0 required).
- **Deck model as single source of truth** — `deck.json` records the narrative
  backbone + ordered slides, each with a one-sentence claim, bullets, figure/
  table refs, speaker notes and verbatim evidence; nothing is rendered that is
  not in the model.
- **Pre-render fail-stop** — `verify_deck.py` refuses a deck whose figure/table
  refs don't resolve to real captions, whose evidence quotes don't occur in the
  parsed material, whose notes duplicate the slide text, or whose numbers-with-
  units can't be found in the source.
- **Figure insertion with a citation-only fallback** — `extract_figures.py`
  pulls the paper's own figures (whole-page PNG via pdftoppm + embedded images
  via pypdf) and `make_deck.py` places `figure_refs[].image` on the right of the
  slide at native aspect ratio while narrowing the text column; when a figure
  cannot be extracted, the slide keeps a traceable citation instead of a
  placeholder or a fabricated redraw.
- **Template-aware editable render** — `make_deck.py` builds a real PPTX with
  `--template` (use the master/layout/theme) or `--adapt` (clear-and-refill a
  starting deck, preserving master/colours/footer), with an on-slide evidence
  footer and real notesSlide speaker notes.
- **Rendered previews** — `export_deck.py` renders PDF + per-page PNGs via
  LibreOffice headless → pdftoppm, recording every backend failure.

## Layout

```
SKILL.md                      # agent-facing workflow (start here)
README.md                     # this file
scripts/
  parse_sources.py            # materials -> locator-indexed inventory
  extract_figures.py          # paper PDF -> candidate figure images (page PNG + embedded)
  init_result.py              # contract-shaped result.json scaffold
  verify_deck.py              # pre-render evidence/integrity fail-stop
  make_deck.py                # deck.json -> editable PPTX (python-pptx)
  export_deck.py              # PPTX -> PDF + PNG previews
  check_result.py             # result.json vs. case output_contract
  diff_deck.py                # per-page diff between two deck.json versions
  self_test.py                # golden self-test: example through the full chain
references/
  deck-schema.md              # deck.json schema + field rules
  output-schema.md            # result.json contract + field mapping
  evidence-mapping.md         # evidence rules + failure modes
  template-compliance.md      # template / text-fit / font rules
  scenario-playbooks.md       # generate / adapt / mixed-material playbooks
examples/                     # synthetic worked example (clearly marked)
SUBMISSION.md
GITHUB_URL.txt
```

## Requirements

- Python 3.9+.
- `python-pptx` (auto-installed by `make_deck.py` if missing) for editable PPTX.
- For previews, ONE of: LibreOffice/`soffice` headless (for PDF) + `pdftoppm`
  (for PNG). Every missing backend is recorded, never silently skipped; the
  PPTX remains the editable source even when preview rendering is unavailable.
- No network access needed beyond the optional `python-pptx` install.

## Quick start

```bash
python scripts/parse_sources.py --input examples/paper.txt --out examples/materials_index.json
python scripts/verify_deck.py examples/deck.json --materials examples/materials_index.json
python scripts/make_deck.py examples/deck.json -o deck.pptx
python scripts/export_deck.py deck.pptx -o exports --report export_report.json
```

Open `deck.pptx` in PowerPoint/LibreOffice: every slide has a title, a bold
claim, bullets, a small "证据: Fig/Table · locator" footer, and speaker notes.
See `examples/README.md` for the full example documentation.

To convert your own paper: run `parse_sources.py` on the material, write a
`deck.json` (schema in `references/deck-schema.md`) with a verbatim quote per
page, then run the commands above. `SKILL.md` documents the agent workflow
around the same scripts, including how to handle missing figures, scanned PDFs,
ambiguous numbers and adapt-a-starting-deck cases.

## Limitations

- Text fit is enforced by length caps + word-wrap (auto-shrink is deliberately
  off); very dense tables should be distilled to a takeaway row, not pasted.
- The skill does not draw or beautify figures; it cites the paper's own figures
  and renders the slide deck. Statistical computation is out of scope.
- CJK rendering depends on a font available on the opening machine; `--style
  '{"font": "..."}'` sets both latin and eastAsia typeface, and any unresolved
  font risk is reported honestly.

## Maintenance

Version stamps live in each script's docstring. The deck schema is
`deck-schema.md` (`deck-v1`); `DEFAULT_CONTRACT` in `init_result.py` /
`check_result.py` is the single point to change the default output contract.
