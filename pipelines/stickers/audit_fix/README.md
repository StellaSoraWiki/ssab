# stickers/audit_fix — audit + fix pass

Sweeps every sticker file on the wiki, plans renames / category fixes /
template fixes, and applies them. Sticker names have two valid forms:
`Sticker <LANG> Pack <Pack> <Character> <ID>` and
`Sticker <LANG> Pack <Pack> <ID>`. Non-EN files with no EN counterpart
get `{{Sticker|parent=...}}` pointing at the highest-resolution version.

Steps: `main` runs `step1_sweep` -> `step2_plan` -> `step3_apply`.
Run: `uv run -m pipelines.stickers.audit_fix.main`.
