# One-off scripts

This directory contains standalone scripts for specific
maintenance tasks. They are independent of the reusable
pipelines, and nothing else imports them.

Read a script and its inputs before running it. One-off scripts
can write to the wiki, and they do not all follow the
plan-by-default rule. Check what a script writes, and what its
arguments mean, before you run it:

```sh
uv run one_shots/your_script.py
```
