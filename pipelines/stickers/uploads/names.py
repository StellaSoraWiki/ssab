# SPDX-License-Identifier: CC0-1.0

"""Character name maps for the upload pipeline (JP/KR source name -> wiki name).

Built from the wiki's own established names (the category roster) and the
guide's cross-reference rule. Anything not in these maps is reported as
uncertain and asked about, never guessed. The maps live in
flags/sources/stickers.yaml.
"""

from core.config import load_flags

_FLAGS = load_flags("sources/stickers")
JP = dict(_FLAGS["legacy_jp_names"])
KR = dict(_FLAGS["legacy_kr_names"])
