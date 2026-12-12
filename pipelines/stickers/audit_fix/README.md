# Check and fix sticker files

Regularly. Checks every sticker file: name,
category, template. Nothing changes until step 2.

## Audit, then apply

Step 1 of 2. Preview the audit changes.

```bash
uv run -m pipelines.stickers.audit_fix.main
```

Stop. Read `plan.json` (repository root). Wrong
rename or category? Fix the file or
`flags/sources/stickers.yaml`; rerun step 1.

Step 2 of 2. Apply the changes to the wiki.

```bash
uv run -m pipelines.stickers.audit_fix.main --apply
```

## Name and parent rules

*   Valid name. `Sticker <language> Pack <pack>
    <character> <number>`; `<character>` optional.
*   Language values. `EN`, `JP`, `KR`, or `CN`.
*   No English counterpart. Audit adds
    `{{Sticker|parent=File:<best other version>}}`.

## Fix a sticker the audit cannot name

*   Unknown character. Left alone, listed in
    `plan.json`. Rename the file yourself.
*   Safe to rerun. Completed changes skipped.
