# posts/smp — Social Media Posts pipeline

Backfills and maintains the wiki's Social Media Posts page across
English, Japanese, and Korean posts.

1.  `smp_step1_inventory` — read the wiki table + file lists
2.  `smp_step2_hunt` (+ `smp_step2b_timeline`, `smp_step2c_windows`,
    `smp_step2d_extra`) — find posts in the Pacchi search feeds
3.  `smp_step3b_wiki_evidence` — wiki-side evidence for matching
    (matching itself: Go `tools/sigmatch`)
4.  `smp_step4_plan` — build the upload/edit plan
5.  `smp_step5_apply` — upload files, update the table
6.  `smp_step6_verify` — verify live state

Run: `uv run -m pipelines.posts.smp.smp_step1_inventory` etc. Pools and match records are in `data/ssab.db`. The plan is in `data/smp_plan.json`.
