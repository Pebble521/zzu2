# academic-presentation

An Agent skill for **evidence-based academic presentation organization**: fix the
report goal and audience profile first, then extract a narrative backbone, plan
one page-level claim per slide with evidence-strength annotation and figure/table
mapping, prepare anticipated Q&A, and render an editable, template-faithful PPTX
with PDF/PNG previews — where the deck must be _scientifically faithful,
audience-appropriate and reviewer-verifiable_, not just pretty.

It exists because generic slide generation fails on exactly these axes: the
abstract/paragraphs pasted in order (main line lost), figure numbers cited that
don't exist in the paper, schematics presented as experimental data, numbers and
units rewritten in transit, conclusions overstated (hypothesis told as fact),
no audience/time adaptation, and notes that either repeat the slide or give no
Q&A preparation. This skill makes those failures structurally hard to ship:

- **Audience & goal first** — `meta.report_goal` (checkable objective) and
  `meta.audience` (prior knowledge → background ratio / terminology scope /
  evidence depth) drive background, terminology and evidence-depth decisions;
  they are strongly recommended, and the same paper is organized differently
  for a lab meeting vs a defense.
- **Time budget arithmetic** — `usable_seconds = minutes×60 − 60` and per-slide
  `time_seconds` must sum to the usable budget, so page count never drifts from
  the narration time.
- **Action titles** — every slide title is a full-sentence claim, not a bare
  section word (`Methods`, `结果`).
- **Material parsing first** — `parse_sources.py` turns PDF/text/CSV/PPTX into a
  locator-indexed inventory (sha256, per-page text, figure/table captions,
  formulas), so every quote is verbatim and page-anchored.
- **Contract-shaped floor deliverable** — `init_result.py` writes a result.json
  with every `output_contract` field present (mirrored from case.json) plus
  `report_plan`/`qna`/`sources`, explicit nulls + reasons; `check_result.py`
  validates the final result.json (exit 0 required).
- **Deck model as single source of truth** — `deck.json` records the narrative
  backbone + ordered slides (one claim + strength + figure/table refs + speaker
  notes + verbatim evidence) + an anticipated-Q&A table.
- **Pre-render fail-stop** — `verify_deck.py` **fails** a deck whose
  figure/table refs don't resolve to real captions, whose evidence quotes don't
  occur in the parsed material, whose notes duplicate the slide text, whose
  narrative main line (question/method/results/conclusion) is missing, or whose
  slide count exceeds the limit. It **warns** (does not block delivery) on a
  thin report goal/audience profile, a Q&A pack with fewer than 3 questions or
  fewer than 3 topics, a timing-sum mismatch, or a bare section-word title.
- **Template-aware editable render** — `make_deck.py` builds a real PPTX with
  `--template` (use the master/layout/theme) or `--adapt` (clear-and-refill a
  starting deck, preserving master/colours/footer), with an on-slide evidence
  footer, the report goal/audience on the title slide, and real notesSlide notes
  including the mapped Q&A.
- **Rendered previews** — `export_deck.py` renders PDF + per-page PNGs via
  LibreOffice headless → pdftoppm, recording every backend failure.
- **Post-render structural audit** — `deckcheck.py` reads the real `.pptx` and
  flags shapes outside the canvas, type below 8 pt, pictures stretched >5% from
  their native aspect ratio, missing title slots and missing page numbers,
  together with master/layout counts. A hard defect must be fixed before
  delivery, so layout and template problems never ship silently.
- **Editorial decisions** — `deck.json` records which claims/evidence were
  `included` and which were `excluded` and why; `verify_deck.py` checks that
  every content slide's claim traces to an `included` decision and that at
  least one `excluded` item is recorded (the取舍 stays reviewable).
- **Golden self-test** — `self_test.py` runs the bundled example end-to-end
  (parse → verify → build → deckcheck) as the reusable regression baseline /
  gain-verifiability evidence.

## Layout

```
SKILL.md                      # agent-facing workflow (start here)
README.md                     # this file
scripts/
  parse_sources.py            # materials -> locator-indexed inventory
  init_result.py              # contract-shaped result.json scaffold (floor deliverable)
  verify_deck.py              # pre-render evidence/audience/Q&A fail-stop
  make_deck.py                # deck.json -> editable PPTX (python-pptx)
  export_deck.py              # PPTX -> PDF + PNG previews (soffice / office-renderer)
  deckcheck.py                # post-render structural audit of the real .pptx
  check_result.py             # result.json vs. case output_contract
  self_test.py                # golden end-to-end self-test
  check_env.py                # runtime environment report
references/
  deck-schema.md              # deck.json (deck-v2) schema + field rules
  output-schema.md            # result.json contract + field mapping
  evidence-mapping.md         # evidence rules + strength annotation + failure modes
  template-compliance.md      # template / text-fit / font rules
  audience-qa-playbook.md     # report goal / audience / narrative / Q&A playbook
  scenario-playbooks.md       # generate / adapt / mixed-material playbooks
examples/                     # synthetic worked example (clearly marked)
SUBMISSION.md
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
python scripts/self_test.py                       # golden end-to-end check
python scripts/parse_sources.py --input examples/paper.txt --out m.json
python scripts/verify_deck.py examples/deck.json --materials m.json
python scripts/make_deck.py examples/deck.json -o deck.pptx
python scripts/export_deck.py deck.pptx -o exports --report export_report.json
```

Open `deck.pptx` in PowerPoint/LibreOffice: every slide has a title, a bold
claim, bullets, a small "证据: Fig/Table · locator" footer, and speaker notes;
the title slide states the report goal and audience. See `examples/README.md`
for the full example documentation.

## Limitations

- Text fit is enforced by length caps + word-wrap (auto-shrink is deliberately
  off); very dense tables should be distilled to a takeaway row, not pasted.
- The skill does not draw or beautify figures; it cites the paper's own figures
  and renders the slide deck. Statistical computation is out of scope.
- CJK rendering depends on a font available on the opening machine; `--style
  '{"font": "..."}'` sets both latin and eastAsia typeface, and any unresolved
  font risk is reported honestly.
- The skill organizes and evidences the presentation; it does not generate the
  scientific conclusions themselves.

## Maintenance

Version stamps live in each script's docstring. The deck schema is
`deck-schema.md` (`deck-v2`); `DEFAULT_CONTRACT` in `init_result.py` /
`check_result.py` is the single point to change the default output contract.
