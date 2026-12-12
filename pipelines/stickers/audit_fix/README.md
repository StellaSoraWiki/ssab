# Sticker audit and fix

Sweeps every sticker file. Plans renames, category fixes, and
template fixes. Applies through the publisher.

Valid names: `Sticker <LANG> Pack <Pack> <Character> <ID>` and
`Sticker <LANG> Pack <Pack> <ID>`. Non-English files with no
English counterpart get `{{Sticker|parent=...}}`.

## Run it

```sh
uv run -m pipelines.stickers.audit_fix.main
uv run -m pipelines.stickers.audit_fix.main --apply
```

No `--apply`, no wiki writes. Review the plan first.
`wiki_writes` overrides `--apply`.

## Exceptions

Applied items are skipped on rerun. Unclear characters are
reported. Never guess a character.

## Configuration

*   `flags/sources/stickers.yaml`: switches, categories, naming.
*   `core/edit-summaries.yaml`: edit summaries.
