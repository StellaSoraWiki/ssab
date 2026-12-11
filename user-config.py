# SPDX-License-Identifier: CC0-1.0

"""Configure Pywikibot with the operator's local settings."""

import os

from core.config import load_flags as _load_flags

family = "ssab"
family_files[family] = os.environ["WIKI_API"]
mylang = family
usernames[family][mylang] = os.environ["WIKI_USERNAME"]
user_agent_format = os.environ["USER_AGENT"].replace("{", "{{").replace("}", "}}")
password_file = None if os.getenv("WIKI_BOT_PASSWORD") else "user-passwords.py"
put_throttle = _load_flags("core/common")["bot_put_throttle_seconds"]
