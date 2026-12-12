# Sticker audit and fix

Checks every sticker file on the wiki. It finds files that
need a new name, a category fix, or a template fix.

Valid names: `Sticker <LANG> Pack <Pack> <Character> <ID>` and
`Sticker <LANG> Pack <Pack> <ID>`. Non-English files with no
English counterpart get `{{Sticker|parent=...}}`.

## Run the audit

See what the audit would change:

```bash
uv run -m pipelines.stickers.audit_fix.main
```

Make those changes on the wiki:

```bash
uv run -m pipelines.stickers.audit_fix.main --apply
```

Look over the list of changes before you make them.

## Handle exceptions

Changes that are already done are skipped if you run the
audit again. If the character in a sticker is unclear, the
file is listed in `plan.json` for a person to decide. Never
guess a character.

## Configure the audit

*   **`flags/sources/stickers.yaml`**. Switches, categories,
    naming.
