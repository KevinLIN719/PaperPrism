# Validate reader: clean-checkout test inputs

The first main-branch run for `4faaa78` failed in Python unit tests:

- Ubuntu: 1 failure, 7 errors; Tutor tests expected local `docs/tutor` and
  `docs/learning` files, which are intentionally excluded from Git.
- Windows: 16 errors; the same missing inputs plus temporary-directory aliases
  rejected by the strict `WorkspaceContext.isolated()` canonical-path guard.

Fix: `tools/tutor_test_support.py` creates synthetic D1/skill-tree/role inputs in
each test's temporary directory and copies public source files for real source
reference checks. The three affected suites patch `study.ROOT` and restore it
through unittest cleanup. Test workspace roots are resolved before use.
No private teaching records are uploaded and no production isolation guard is
relaxed. No model calls or user-data migration are needed.

Validation: affected 20 tests pass. A clean tracked-files-only copy passes all
371 discovered Python tests (84 existing optional-sample skips), 45 frontend
scripts, Ruff, public parse/table baselines, and 121 static-demo resource checks.
The demo rebuild comparison follows Git's LF normalization.
