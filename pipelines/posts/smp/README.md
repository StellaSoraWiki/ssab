# Fill in older Social Media Posts

Backfill only. Missing older posts; wrong rows.

New posts. Use the [daily tracker](../tracker/README.md).

Steps 1 to 7. Wiki unchanged. Step 8 applies;
step 9 checks.

## Gather and match the missing posts

Step 1 of 9. List known posts.

```bash
uv run -m pipelines.posts.smp.smp_step1_inventory
```

Step 2 of 9. Search for missing posts.

```bash
uv run -m pipelines.posts.smp.smp_step2_hunt
```

Step 3 of 9. Sort found posts by date.

```bash
uv run -m pipelines.posts.smp.smp_step2b_timeline
```

Step 4 of 9. Find unsearched date ranges.

```bash
uv run -m pipelines.posts.smp.smp_step2c_windows
```

Step 5 of 9. Search those ranges.

```bash
uv run -m pipelines.posts.smp.smp_step2d_extra
```

Step 6 of 9. Check cross-language matches on the wiki.

```bash
uv run -m pipelines.posts.smp.smp_step3b_wiki_evidence
```

## Plan the changes

Step 7 of 9. Write the plan.

```bash
uv run -m pipelines.posts.smp.smp_step4_plan
```

Stop. Read `data/smp_plan.json`. Wrong change? Fix
settings or stored posts; rerun step 7.

## Apply, then verify

### Optional: apply to some series only

Instead of step 8, replace `<series>` with one or
more names, such as `"Nova Manga"`.

Apply the plan to those series only.

```bash
uv run -m pipelines.posts.smp.smp_step5_apply --apply --series <series>
```

Step 8 of 9. Apply the plan.

```bash
uv run -m pipelines.posts.smp.smp_step5_apply --apply
```

Step 9 of 9. Check the page.

```bash
uv run -m pipelines.posts.smp.smp_step6_verify
```

## Fix a skipped row

*   Correct rows. Left alone.
*   Unexpected row. Skipped, never overwritten;
    recorded in `smp-apply.log`.
*   Fix. Edit the wiki row or settings; rerun steps
    7 to 9.

## Settings

*   `flags/sources/posts.yaml`. Series, section
    names, match strictness.
*   `backfill_windows.yaml` (this directory).
    Ranges for steps 4 and 5.
