---
name: microsoft-writing-style
description: Apply Microsoft's writing and terminology guidance using the locally captured Learn pages; refresh the local reference when requested.
metadata:
  short-description: Microsoft writing style and local reference
---

# Microsoft Writing Style

Use the locally captured Microsoft Learn reference in `reference/pages/` for Microsoft writing and terminology guidance. Each file represents one Learn TOC article, and `reference/manifest.json` records its title, TOC hierarchy, source URL, and content hash. Preserve the source distinction between requirements, recommendations, examples, and terminology entries. For Microsoft guidance that conflicts with project-specific instructions, follow the project instructions.

The reference is generated from the official Learn TOC and each article's `?accept=text/markdown` response. Use the local files for normal work; don't fetch the guide again unless asked to refresh it. The files preserve Microsoft source wording and syntax, so treat them as reference excerpts rather than adopting their markup mechanics as project conventions.

The captured reference pages are Microsoft's Microsoft Writing Style Guide, © Microsoft, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), sourced from <https://learn.microsoft.com/en-us/style-guide/>.

Refresh online, retaining an input bundle for offline rebuilds and review. Use a new, empty archive directory for a fresh refresh; reuse the same archive only to resume an interrupted capture. Successful article responses are cached so a resumed run retries only missing pages:

```sh
uv run --no-project python .agents/skills/microsoft-writing-style/scripts/refresh.py refresh \
  --output .agents/skills/microsoft-writing-style/reference \
  --archive /path/to/captured-input
```

If Learn throttles or omits articles, supply the official PDF. The refresh verifies its 980 article starts against the TOC and uses extracted PDF text only for missing Markdown pages:

```sh
uv run --isolated --no-project --python 3.13 --with pypdf python \
  .agents/skills/microsoft-writing-style/scripts/refresh.py refresh \
  --output .agents/skills/microsoft-writing-style/reference \
  --archive /path/to/captured-input \
  --pdf-fallback /path/to/style-guide.pdf
```

Build from a previously captured bundle without network access:

```sh
uv run --isolated --no-project --python 3.13 --with pypdf python \
  .agents/skills/microsoft-writing-style/scripts/refresh.py build \
  --input /path/to/captured-input \
  --output /path/to/snapshot \
  --pdf-fallback /path/to/style-guide.pdf
```

The PDF fallback is optional if the archive already includes every response. It fills only missing articles.

Compare the generated directory with the prior snapshot to review content changes. The manifest records source date (`ms.date` or the PDF metadata date), format, TOC hierarchy, URL, and content hash. Output is byte-stable for identical inputs; it does not embed refresh time. PDF fallback is plain extracted text and may lose page layout, tables, or images; it is clearly marked in the manifest and page header.
