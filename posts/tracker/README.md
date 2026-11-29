# posts/tracker — daily tracker

`tracker_main` is the incremental daily tracker: it polls the OPML/Pacchi
series feeds and the Bilibili CN feed, stops at already-known posts
(never deep-pages — the pools are backfilled), matches new images with
the Go engine, uploads new post files in EN/JP/KR/CN in source-native
format, and adds rows to the Social Media Posts and Stella Odyssey
pages. Unmatched out-of-series posts are reported, not auto-filed.

Run: `uv run -m posts.tracker.tracker_main`. State: `data/tracker_*.json`.
