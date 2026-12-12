# SPDX-License-Identifier: CC0-1.0

"""Run the sticker audit and correction workflow: sweep, plan, apply.

Usage:
  python3 main.py          # sweep + plan only, no wiki changes
  python3 main.py --apply  # sweep, plan, and apply edits to the wiki
"""

import sys

from core.cli import apply_parser
from pipelines.stickers.audit_fix import step1_sweep, step2_plan


def main(argv=None):
    args = apply_parser(
        "Sweep, plan, and optionally apply sticker corrections"
    ).parse_args(argv)
    step1_sweep.main()
    step2_plan.main()
    if args.apply:
        from pipelines.stickers.audit_fix import step3_apply

        step3_apply.main(["--apply"])
    else:
        print("main: plan only, nothing applied (pass --apply to write)")


if __name__ == "__main__":
    sys.exit(main())
