# posts/tracker — daily tracker

`tracker_main` is the incremental tracker. It polls configured sources
newest-first and stops paging when it reaches known posts. Source pools are
backfilled separately:

- Pacchi series searches and the configured English, Japanese, and Korean
  account timelines,
- the Bilibili feed for Chinese posts (`x/polymer/web-dynamic/v1/opus/feed/space`
  for the Chinese account, plus one detail call per new post), appended to
  the Chinese post pool in `data/ssab.db` using the shared post record format. The
  Bilibili route covers image posts; video posts are not covered (see
  `BILIBILI_CN.md`).

New posts are matched by image signature, uploaded in their source-native
format, and added to the appropriate wiki pages. Unmatched posts are
reported for review rather than filed automatically.

Run the tracker from the repository root.

```sh
uv run -m posts.tracker.tracker_main
```

The tracker saves its state and report in `data/ssab.db`.
