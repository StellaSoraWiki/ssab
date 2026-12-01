# posts/cn — Bilibili CN pipeline

Fetches CN posts from the official Bilibili account's opus feed
(unauthenticated,图文 only — no videos), matches them to EN/JP/KR posts
with the Go engine, and uploads CN files mirroring the EN categories.
See root `BILIBILI_CN.md` for the API mapping and risk-control behaviour
(exponential backoff on -412/-352/-799, checkpointed after every page).

Steps: `cn_step2_hunt_bilibili` -> `cn_step3_match_prep` ->
`cn_step5_apply`. Run: `uv run -m posts.cn.cn_step2_hunt_bilibili`.
The pool and match records are in `data/ssab.db`. Plans and apply checkpoints are JSON files.
