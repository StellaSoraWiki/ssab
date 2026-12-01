---
name: google-markdown-style
description: Apply Google’s documentation and Markdown guidance when writing or reviewing repository Markdown, README files, and prose documentation.
---

# Google Markdown style

Use Google’s documentation guidance for document structure, wording, links, examples, and README content. These sources describe portable editorial and Markdown practices. A recommendation that depends on Google’s internal rendering systems, templates, or infrastructure is not a requirement for this repository; use the repository’s supported Markdown renderer and local conventions in those cases.

Read the relevant verbatim offline source:

- [Overview and document types](references/google-styleguide/docguide/README.md)
- [README guidance](references/google-styleguide/docguide/READMEs.md)
- [Best practices](references/google-styleguide/docguide/best_practices.md)
- [Documentation philosophy](references/google-styleguide/docguide/philosophy.md)
- [Markdown style](references/google-styleguide/docguide/style.md)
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
