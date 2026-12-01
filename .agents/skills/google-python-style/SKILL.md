---
name: google-python-style
description: Apply Google’s Python conventions when writing, reviewing, or explaining Python code in this repository.
---

# Google Python style

Use the Google Python Style Guide for Python formatting, naming, documentation, and language-usage decisions. Prefer its guidance where it is specific; where it is silent, follow the repository’s existing design and Python conventions.

Read the relevant verbatim offline source when a detail is unclear:

- [Python Style Guide](references/google-styleguide/pyguide.md)
- [Source revision and license](references/google-styleguide/SOURCE.md)

The checked-in lock pins the source revision and file hashes. Refresh by full
commit SHA or resolve Google's current `gh-pages` tip explicitly:

```sh
uv run python tools/style-guides/refresh_google_styleguides.py --refresh --revision FULL_SHA
uv run python tools/style-guides/refresh_google_styleguides.py --refresh --latest
```

Regenerate from the locked snapshot offline, then verify the copies:

```sh
uv run python tools/style-guides/refresh_google_styleguides.py --build
uv run python tools/style-guides/refresh_google_styleguides.py --check
```
