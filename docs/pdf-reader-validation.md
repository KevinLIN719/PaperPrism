# PDF reader maintenance validation

The reader indexes native captions on every physical page, including post-reference figures and appendix labels. Catalogue entries have stable IDs and optional paragraph links, so existing paragraph IDs and saved reading work remain intact.

Native table fallbacks cover constrained aligned tables, wrapped individual column names, numbered regression models and explicitly displayed sparse cells. Uncertain native-text blanks stay blank with a source-check warning and are shown by original page rather than automatically merged. These checks do not establish general support for merged/grouped headers, scanned PDFs or arbitrary table layouts.

## Native table regression sample

### December 17 figure overlap check

The catalogue scan now lists `overlapping_items` and reports `overlapping_pairs`. It counts two distinct entries once per physical page when any of their regions intersect by more than 12% of the smaller region. On the same 46 papers and 1,311 pages, the count fell from 31 pairs to zero. This check cannot establish that every figure is complete or that all captions were found.

The catalogue diff reported 47 changed bounds and one removal. Llama 2 page 33 had a wrapped body reference to Figure 22 as well as its actual caption. The actual caption remains. The new scan contains 722 entries with 694 located and 28 caption-only. Browser checks exercised 17 figures at two widths. Recheck asymmetric columns with Llama 2 page 3 and DETR page 12.

### Tables above their captions

The following December 17 scan added candidate regions to all 28 remaining caption-only entries. The diff against the preceding scan contained 28 additions of regions and no other changes. All 722 detected entries now have candidates across 46 papers and 1,311 pages. The scan reports zero overlapping pairs and zero invalid bounds. These results do not measure missed captions, completeness of individual crops, or correctness of extracted cells.

Eight of those 28 entries returned 32 rows and 98 cell positions in total. They include MAE Table 6, Scientific Reports Tables 2 and 6, and Llama 2 Tables 5, 17, 30, 35 and 41. The remaining twenty are for visual inspection. In particular, PaLM Table 27 only includes its final page fragment. Mask R-CNN Table 2 contains multiple panels. A grid detected inside a single panel must not be reported as the entire table. Use `python -m unittest tools.test_above_caption` for regression checks.

These cases are a separate development group and should not be added to the six-paper totals below.

### Table sample

With the six local PDFs listed in `tools/fixtures/table_holdout.json`, run
`python tools/evaluate_table_holdout.py --strict --output test-results/reading-validation/table-regression.json`.
The filename retains the original discovery name. All six papers have since informed development.
The unit is a table segment on one physical PDF page. A continued table can contribute several segments.

| Local sample | Segments | With rows | Rows | Cells including labels |
| --- | ---: | ---: | ---: | ---: |
| c1_jmlr | 11 | 11 | 67 | 330 |
| c2_aps_ligo | 1 | 1 | 6 | 30 |
| c4_nber_w29649 | 17 | 17 | 199 | 1,046 |
| c5_llm_survey | 21 | 17 | 334 | 2,462 |
| c6_two_in_one_acl | 8 | 8 | 92 | 718 |
| c8_arxiv_cjk | 5 | 5 | 67 | 971 |
| Total | 63 | 59 | 765 | 5,557 |

The six new survey segments cover a double-rule checklist, complexity expressions with integer exponents, repeated metric groups, circled codes, hierarchical tasks and paired instruction scores. Tables 7, 18, 19 and 20 still require the original formula images. Their 44 preview positions support navigation only. Table 19 retains the undecodable numeric symbol warning.

The manifest preserves a reviewed exclusion for a prose reference to Table 3 on NBER page 26. Table 8 is the caption on that page. Strict mode checks label and page drift and the structure of returned rows. Inspect the no-row count separately. A blank cell counts as a position in a row. Only targeted values and geometry are checked against the source. Use `--manifest` for a separate sample with paths, SHA-256 digests and reviewed number/page pairs. The script rejects duplicate bytes and overlap with these six papers. The operator must also check for related versions and overlap with other development papers.

The numeric reader compares exact vector outlines for selected broken glyph mappings. The mappings can stop matching when the renderer or font changes. Tests cover unknown shapes, repeated or misplaced candidates, missing signs, and decimal alignment of parenthetical values. A PDF can silently drop a symbol without leaving a replacement character. A visual check of ACL page 3 confirmed the printed pair `84.77 0.41` with no operator. Keep the space and warn on row 9 in the MNLI mismatch column.

The optional `anchors` entries group reviewed cells by table number and physical page. Each check uses a one-based row and column followed by the effective heading and literal cell. Strict mode fails on a mismatch even when every row still has the expected width. The 69 checks include empty positions, tick marks, direction arrows, superscripts and panel changes. Rows count continuously across panels within one page.

Each optional `shapes` entry records the table number, physical page, extracted row count and total cell count. These are regression snapshots of the extractor. Review changes against the PDF before updating them. Strict mode flags changes in either direction, including a previously readable table returning zero rows.

To compare catalogue geometry after editing layout code, run `python tools/compare_pdf_catalogues.py before.json after.json --output changes.json` with two reports from `tools/evaluate_pdf_catalogue.py`. The comparison joins identical PDFs by digest, then entries by stable ID. It reports removed papers, missing entries and lost regions with a nonzero exit code. Inspect additions and changed bounds in the output even if the exit code is zero.

The December 16 scan covered 46 papers and 1,311 pages. It found 723 entries, including 695 with regions and 28 with only a caption. Compared with the previous 726-entry scan, five entries gained regions and seven survey tables changed bounds. The comparison returned a nonzero status for three removals. Visual review confirmed that the labels Fig 3, Fig 4 and Fig S6 on PRX page 13 were references inside Table II. That table now has a region and 12 data rows. No existing region disappeared. These counts measure changes on a development sample. They cannot detect captions missed by both versions.

The isolated browser runs covered 24 tables at 1440 and 768 pixels. These checks compare displayed rows and headers with the API and exercise saving, page navigation and export source counts. The optional PaLM, Llama 2 and GPT-4 regressions in `tools/test_text_lists.py` are separate from the six-paper counts. For parallel percentage lists, check that selecting an item from the right half jumps to that half. For figures, `tools/test_figure_isolation.py` checks body coordinates separately from captions on 11 examples.

Grouped and rotated tables use the header specific to each row. On c8_arxiv_cjk page 6 the printed page number overlaps a measurement. Check the value 0.155, the change from 22 to 8 columns for the final five rows, and the source jump in the original orientation. Keep image masks during PDF text layout to avoid joining VGG table data to its caption. The catalogue drops image payloads after layout and reuses text blocks per page.

## Reproducible clean-checkout checks

Install Python 3.11+, Node.js 22 and the development requirements in a fresh virtual environment:

```sh
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m unittest discover -s tools -p "test_*.py"
python tools/check_public_samples.py
```

Run each `tools/test_*.cjs` script with Node.js. GitHub Actions runs these checks on Ubuntu and Windows. The workflow copies the tracked NBER sample into the ignored imported-paper test location so its real-PDF unit cases execute. Tests requiring the optional local Scaling paper are explicitly skipped when that paper is absent.

The public checker requires all four tracked `demo_papers` PDFs. It compares paragraph counts, body-character counts and exact paragraph-text hashes, then runs 14 NBER caption/table gold checks. The four text baselines were also compared with existing local parse caches before being recorded. It does not read the local store or call a model.

`python tools/check.py` remains the broader local gate, using the original five-paper baseline and any available current-version store caches. Those private/local files are not required by public CI.

## Reviewed NBER scope

| Table | Physical page | Body rows | Body cells |
| --- | --- | --- | --- |
| 1 | 53 | 11 | 55 |
| 2 | 54 | 11 | 77 |
| 3 | 55 | 9 | 81 |
| 4 | 56 | 9 | 27 |
| A.1 | 67 | 5 | 25 |

The 265 body cells include row labels and original blanks; they are not 265 independent tables. Gold data for Tables 2 and 3 is stored in `tools/fixtures/nber_sparse_tables.json`. Coefficient stars, parenthetical rows, model columns, original dashes and native blank positions are preserved. Row-source geometry is checked against original PDF text, including the two sideways tables.

Local headless-reader checks covered 1440 and 768 pixel widths, all five tables, source navigation, sparse warnings, the 31-entry catalogue and preservation of the original 209 paragraphs. These browser checks do not use the user's desktop session.

Further work includes a paper-level held-out corpus, at least 200 manually annotated figures/tables, boundary accuracy, merged cells, complex continuations and an OCR route for scanned pages. Native candidate counts are not recall or geometry-accuracy metrics.

## Non-NBER development batch 1

The first local cross-paper batch uses BART (`c1_acl_bart.pdf`), FPN (`c1_cvpr_fpn.pdf`) and a Nature Communications article (`c2_natcomm.pdf`). The optional source PDFs remain outside Git. Reviewed caption/page sets and the growing table gold records are in `tools/fixtures/cross_paper_batch1.json`, with source PDF hashes to identify the exact reviewed versions.

Run `python tools/evaluate_cross_paper_batch.py` when all three samples are available under `papers_audit`. The evaluator does not download papers, read personal stores or call a model. Real-paper unit cases explicitly skip when the optional batch is absent; synthetic cases still exercise reference rejection, panel descriptions, caption ownership and the caption-below fallback.

The batch covers 29 genuine caption/page entries. Fixes recover BART Figure 1's connected diagrams and small panel descriptions, replace caption-only legacy candidates with verified native body geometry, exclude four FPN prose references from the catalogue, restore FPN Table 2's body, and detect the unpunctuated sideways Table 1 in the journal sample.

BART Tables 5–8 have 13 body rows and 41 reviewed body cells. A constrained caption-below fallback preserves units, percentages, an originally blank stub heading, dataset text above the metrics, and the superscript footnote marker as plain text. The source header text is displayed separately and participates in continuation compatibility checks. Extra/missing columns, separated grouped titles, unrelated nearer captions and rule-crossing words are refused. A caption-only anchor remains available to the older strict unruled-text fallback without advertising an unconfirmed body as a selectable region.

This is a development batch with targeted boundary checks, not a held-out geometry benchmark. The first batch left FPN Tables 3–4, complex BART tables and journal compound cells pending; the second batch below supersedes that status. The existing parser's paragraph text/order and user records remain unchanged; the catalogue candidate geometry is refined independently.


## Non-NBER development batch 2 (2026-12-12)

The same three source versions now have 14 reviewed table records: BART Tables 2–8, FPN Tables 1–6, and the sideways journal Table 1. This is 89 data rows / 789 cells including row labels and native blanks, plus four FPN section rows kept in place (42 additional physical cells). Compared with batch 1, ten tables gain complete native rows (76 data rows / 748 cells). These are development gold checks, not held-out accuracy estimates.

`table_open_grid.py` recovers caption-below tables with persistent vertical partitions and open outer borders. It restores FPN Tables 3–4 body bounds and reads Tables 1–6 without accepting the old extractor's partial grid. Empty check-mark cells, hyphens, section labels and native footnote text remain explicit. Group names are attached to metrics only when actual upper-band vertical boundaries prove the span; `test-dev` / `test-std` and ResNet-50 / ResNet-101 remain distinct. These structures always stay separate with a source-page warning.

`table_aligned_composite.py` uses three matching horizontal rules plus strict left alignment to preserve the journal table's 26 rows / 312 cells. Parenthetical tuples remain literal text; ancestor/summary blanks, dashes, raised footnote letters and the wrapped final row label are retained. It rejects shifted columns, missing columns and prose in numeric cells. Footnotes below the body rule are excluded from data.

The caption-below reader also supports complete slash-valued cells, original hyphens, per-column two-level headers, consistently left-aligned numeric columns, and internal row separators. Repeated metric groups require both an exact repeated sequence and centered group-title evidence. BART Tables 2–4 now retain their dataset/metric paths, missing-value marks and original precision. Negative cases cover shifted titles, nonrepeated metrics and rules crossing glyphs.

The optional source hashes and all 14 table cell/header expectations live in `tools/fixtures/cross_paper_batch1.json`; focused FPN/journal fixtures support direct regressions. `tools/evaluate_cross_paper_batch.py` writes batch 2 results with implementation fingerprints, verifies the 29 caption/page entries, checks exact table cells and checks that paragraph text/page/kind/order remains unchanged. Synthetic tests do not need private PDFs.

Wide-table dialogs have a horizontal-scroll hint, keyboard-focusable scroll area and minimum table/label widths. Local headless checks use a temporary library, retain an injected note, test both 1440/768 widths, table display and row-source jumps, and never operate the user's desktop. BART Tables 1 and 9, scanned pages and broader held-out geometry evaluation remain pending.


Validation for this batch includes all Python regressions, 24 front-end scripts, Ruff, four public PDF text digests and 14 NBER checks. The existing five parser baselines and nine local cached papers also passed the read-only paragraph comparison. Local verification reports and implementation hashes are under `test-results/cross-paper-batch2`; that directory is not published. This batch remains on a local development branch, without a commit or push.


## Non-NBER development batch 3 (2026-12-12)

BART Tables 1 and 9 now have exact source-cell regressions. Table 1 retains the upper-level stub, six dataset/metric columns, 12 data rows and the original BART Base section row. Table 9 restores the previously clipped upper body and keeps five paired prose rows, source line breaks and hyphens. `table_ruled_text.py` requires full-width row rules, a persistent body gutter, complete cells and exact native-word accounting. Cross-rule and cross-column words are rejected rather than rewritten.

Expanded regressions add MAE, Mask R-CNN, Dropout and two Attention source versions. Together with the initial batch this covers seven distinct papers / eight PDF versions / 94 pages / 78 catalogue snapshots. The added snapshots test regression stability, not independent recall or all-page geometry accuracy. MAE Table 7 and Mask R-CNN Table 1 have reviewed cell expectations. The expansion fixed a wrapped Table 1 reference inside MAE Figure 9's caption and duplicate parent-title text on a middle metric column.

The Attention Table 1 body is now selectable using aligned rules, header geometry and native mathematical-font evidence. This does not transcribe its mathematical expressions. Five manually specified display-equation anchors were separately diagnosed: native PDF text exists but corresponding parsed paragraphs are absent. A future independent stable-ID equation geometry layer must preserve paragraph IDs and user records; formula UI/transcription remains pending.

Run `python tools/evaluate_cross_paper_expanded.py` with the optional sources from `tools/fixtures/cross_paper_expanded.json`; source versions are pinned by SHA-256. The original evaluator now defaults to batch 3 output and includes all nine BART tables. All 196 Python tests, 24 front-end scripts, Ruff, four public PDF digests and 14 NBER checks passed. Twelve isolated headless paper/width scenarios checked 1440/768 layouts, new table displays, source jumps, Attention selection and note preservation. Reports stay local under `test-results/cross-paper-batch3`.


## Native display-equation geometry (2026-12-12)

The figure-catalogue API now adds an independent `equations` array without changing `items` or parsed paragraph IDs. The reader offers numbered original-page jump/highlight buttons. Conservative native-font/equality/geometry evidence locates seven display-equation candidates in Attention, including the previously diagnosed anchors and the attention fraction's denominator. Figure/table regions and ambiguous shared fragments are excluded. Raw fragments are not presented as mathematical transcription; rotated pages, unknown math fonts, scan OCR and equations without equals remain outside this first pass.

Validation: 199 Python tests, 24 Node scripts, Ruff, four public PDF digests and 14 NBER checks passed. Three targeted tests passed after the final rotation guard. Independent headless runs at 1440/768 checked 14 source jumps and retained the original 96 paragraphs and injected note. Reports are local under `test-results/equation-batch1`. This is a targeted development check, not general formula recall.


## Formula reading and two-prefix numeric tables (2026-12-12)

`/api/equation-read` accepts either a current equation candidate ID or a validated manual source region. A configured vision model receives the crop and bounded nearby evidence, produces LaTeX/Chinese mathematical reading/symbols/citations/conditions, then reviews the candidate in a second request. Only explicit complete responses and valid supplied source indices are accepted. Conflicts/uncertainty remain `needs_review`; `model_reviewed` is not mathematical proof or human verification. The UI shows copyable LaTeX as text, not executed TeX, alongside source navigation. No automatic batch inference or retry is introduced. Real model accuracy has NOT been measured: tests use simulated responses and actual local PDF crops. Image capability of the configured model remains to be validated.

MAE Tables 3–5 add 13 reviewed data rows / 70 cells. Two text-label columns, native blanks/dashes, stable left alignment, shared label gutters, two-level metric groups and tightly constrained open-edge native blocks are preserved. This raises the cell regression set to 21 tables / 1,033 cells. Expanded snapshots, four public text digests and 14 NBER checks passed; 205 Python tests, final targeted checks, 24 Node scripts and Ruff passed. Four isolated headless paper/width scenarios exercised source navigation, simulated formula UI and these tables without desktop or clipboard changes.

`tools/census_pdf_layouts.py` samples the first six and last two physical pages of twelve additional local PDFs: 96 sampled pages and 55 observed candidates. The output is a failure-discovery inventory, NOT recall, geometric correctness, cell accuracy or a held-out score. Low-native-text scans and remaining CLIP/OPT/GAN/Chinese/rotated cases feed the maintenance queue. All reports remain local under `test-results/equation-reading-batch1` and `test-results/layout-census-batch1`.


## Live image checks and layout repairs (2026-12-12)

The configured vision route passed a synthetic digit-image probe with reasoning disabled; the initial short reasoning-enabled probe was inconclusive, not evidence of absent image capability. `tools/check_vision_capability.py` is an explicit `--live` opt-in probe and never sends papers. Three real transcription/review runs covered two public Attention formula structures. Manual source comparison found matching fractions/transposes/subscripts/exponents, but semantic outputs still included excess absence claims; same-model second-pass review did not eliminate them. Results remained `needs_review`. This is targeted evidence, not general formula accuracy. The UI now separates assumptions, scoped uncertainties and review issues.

Native monospaced-code evidence recovers CLIP Figure 3. OPT Table 1 adds nine rows / 54 reviewed cells with numeric model names, scientific notation, scaled suffixes and right alignment. GAN Table 1 adds four rows / 12 cells with literal mean-plus/minus-error strings; bare two-number cells remain rejected. Open-grid tails need numeric evidence to avoid elongated-rule overreach. Wrapped body references no longer start false captions; a narrowly constrained bilingual-title continuation restores the CRAD Table 1 title and removes its duplicate. Chinese cell reading remains pending.

The cell regression set now contains 23 tables / 1,099 data cells. `tools/fixtures/layout_repairs.json` pins the optional source versions. All 210 Python tests, 24 Node scripts, Ruff, four public text baselines and 14 NBER checks passed. Eight isolated headless paper/width scenarios verified the four new layout cases and preserved notes/paragraph counts. Local reports are in `test-results/layout-fixes-batch1`, with live-model evidence separately under `test-results/vision-capability`. No code was committed or pushed in this batch.
