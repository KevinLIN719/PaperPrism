# PDF reader maintenance validation

The reader indexes native captions on every physical page, including post-reference figures and appendix labels. Catalogue entries have stable IDs and optional paragraph links, so existing paragraph IDs and saved reading work remain intact.

Native table fallbacks cover constrained aligned tables, wrapped individual column names, numbered regression models and explicitly displayed sparse cells. Uncertain native-text blanks stay blank with a source-check warning and are shown by original page rather than automatically merged. These checks do not establish general support for merged/grouped headers, scanned PDFs or arbitrary table layouts.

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
