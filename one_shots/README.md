# One-off scripts

These scripts handle one-time maintenance jobs. Nothing else
in ssab uses them, and most editors never need them.

Read a script all the way through before you run it. Some
scripts change the wiki as soon as they start, without
showing you what they'll do first. If you can't tell what a
script will change, don't run it. Ask its author.

Replace `<script>` with the name of the script file,
without the `.py` ending.

Then run it.

```bash
uv run one_shots/<script>.py
```
