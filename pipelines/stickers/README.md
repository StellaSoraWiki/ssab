# Sticker pipelines

Fetch a new pack from its published sources, verify the
characters from the sheet, then plan and upload it. The pack
manifest in `packs/` names each language's source locator and,
once verified, the character of every sticker.

Download one pack and build its verification sheets:

```bash
uv run python -m pipelines.stickers.main fetch 18
```

Print the upload plan. Nothing changes on the wiki:

```bash
uv run python -m pipelines.stickers.main plan 18
```

Upload the pack. Nothing changes on the wiki until you add
`--apply`:

```bash
uv run python -m pipelines.stickers.main upload 18 --apply
```

Character names come from `character_names.yaml`, generated
from a StellaSoraData checkout. Regenerate it when new
characters ship:

```bash
uv run python -m pipelines.stickers.characters PATH
```

*   [Audit and fix existing sticker files](audit_fix/README.md)
*   [Legacy pack uploads](uploads/README.md)
