---
name: google-go-style
description: Apply Google’s Go conventions when writing, reviewing, or explaining Go code in this repository.
---

# Google Go style

Use Google’s Go style guide as the repository’s authority for Go style decisions. Follow the language guide and its linked decisions and best practices when they apply. Preserve correctness and established project APIs where style guidance leaves room for judgment.

Read the relevant verbatim offline source when a detail is unclear:

- [Guide index](references/google-styleguide/go/index.md)
- [Go guide](references/google-styleguide/go/guide.md)
- [Decisions](references/google-styleguide/go/decisions.md)
- [Best practices](references/google-styleguide/go/best-practices.md)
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
