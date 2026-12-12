# Sticker audit and fix

This workflow sweeps every sticker file on the wiki, plans
renames, category fixes, and template fixes, and applies them
through the publisher.

Sticker names have two valid forms:
`Sticker <LANG> Pack <Pack> <Character> <ID>` and
`Sticker <LANG> Pack <Pack> <ID>`. Non-English files with no
English counterpart get `{{Sticker|parent=...}}` pointing at the
highest-resolution version.

## Run it

Run from the repository root:

```sh
uv run -m pipelines.stickers.audit_fix.main
uv run -m pipelines.stickers.audit_fix.main --apply
```

Without `--apply`, the sweep and plan run and nothing is applied.
Review the plan, then pass `--apply` to write. The `wiki_writes`
switch in `flags/sources/posts.yaml` overrides `--apply`. The
steps are `step1_sweep`, `step2_plan`, and `step3_apply`. The
driver runs them in order.

## Exceptions

Already-applied items no longer match the plan and are skipped,
so rerunning is safe. If a sticker's characters are unclear, the
plan reports it for a human decision. Never guess a character.

## Configuration

*   Switches are in `flags/sources/stickers.yaml`.
*   Categories and naming rules are in the same flags file. Edit
    summaries come from `core/edit-summaries.yaml`.
