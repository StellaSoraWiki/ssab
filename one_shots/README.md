# one_shots

Dated one-shot scripts (`YYYY-MM-DD-<name>.py`), each written for a
single migration or fix and kept for provenance. They are not part of
the reusable pipelines and are not expected to be re-run; read the
docstring in each file for what it did and why. Run by path if ever
needed: `uv run one_shots/<file>.py`.
