# Check and fix sticker files

Run the audit when sticker files on the wiki might have the
wrong name, category, or template. The audit checks every
sticker file and lists what it would fix. You review the list
before anything changes.

A valid name looks like
`Sticker <language> Pack <pack> <character> <number>` or
`Sticker <language> Pack <pack> <number>`, where `<language>`
is `EN`, `JP`, `KR`, or `CN`. If a non-English sticker has no
English counterpart, the audit adds
`{{Sticker|parent=File:<best other version>}}` so readers can
find the best copy.

## Check the stickers

Step 1 of 2. See what the audit would change.

```bash
uv run -m pipelines.stickers.audit_fix.main
```

Read the list. If a rename or category looks wrong, don't
apply it. Fix the file or the settings in
`flags/sources/stickers.yaml` first, then run step 1 again.

Step 2 of 2. Make the changes on the wiki.

```bash
uv run -m pipelines.stickers.audit_fix.main --apply
```

## If something needs your decision

If the audit can't tell which character a sticker shows, it
leaves the file alone and lists it in `plan.json` for you.
Open the sticker, decide who it is, and rename the file
yourself. The audit won't guess, and neither should you.
Running the audit again is safe. It skips changes it already
made.
