# Chinese post pipeline

Manages social media posts and stickers for Stella Sora Wiki.

Run the Bilibili fetch from the repository root.

```sh
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

The pool and match records are in `data/ssab.db`.
Plans and apply checkpoints are JSON files.
