# posts/odyssey — Stella Odyssey pipeline

The original five-step pipeline for the Stella Odyssey comic series:
`step1_inventory` -> `step2_hunt` -> `step3_match` -> `step4_plan` ->
`step5_apply`. Same shapes as SMP; SMP generalised it. State in
`data/ssab.db` and the JSON plan. Run: `uv run -m pipelines.posts.odyssey.step1_inventory` etc.
