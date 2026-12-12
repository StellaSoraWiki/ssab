# Sticker audit and fix

**Routine. Plans by default. `--apply` writes.**

Sweeps every sticker file. Plans renames, category fixes, and
template fixes. Applies through the publisher.

Valid names: `Sticker <LANG> Pack <Pack> <Character> <ID>` and
`Sticker <LANG> Pack <Pack> <ID>`. Non-English files with no
English counterpart get `{{Sticker|parent=...}}`.

## Run the audit

```bash
uv run -m pipelines.stickers.audit_fix.main
uv run -m pipelines.stickers.audit_fix.main --apply
```

Review the plan before applying.

## Handle exceptions

Applied items are skipped on rerun. Unclear characters land
in `plan.json` as report-only items. Never guess a character.

## Configure the audit

*   **`flags/sources/stickers.yaml`**. Switches, categories,
    naming.
