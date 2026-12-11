# SPDX-License-Identifier: CC0-1.0

"""Run the sticker audit and correction workflow: sweep, plan, and apply.

Usage:
  python3 main.py            # full run (applies edits to the wiki)
  python3 main.py --dry-run  # sweep + plan only, no wiki changes
"""

import sys, os
from pipelines.stickers.audit_fix import step1_sweep, step2_plan

if __name__ == "__main__":
    step1_sweep.main()
    step2_plan.main()
    if "--dry-run" in sys.argv:
        print("main: dry run, nothing applied")
    else:
        from pipelines.stickers.audit_fix import step3_apply

        step3_apply.main()
