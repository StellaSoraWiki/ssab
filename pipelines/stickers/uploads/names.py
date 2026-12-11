# SPDX-License-Identifier: CC0-1.0

"""Character name maps for the upload pipeline (JP/KR source name -> wiki name).

Built from the wiki's own established names (the category roster) and the
guide's cross-reference rule. Anything not in these maps is reported as
uncertain and asked about, never guessed.
"""

JP = {
    "アヤメ": "Ayame",
    "ウィロー(水着)": "Suntide Willow",
    "ウィロー": "Willow",
    "コゼット": "Cosette",
    "コハク": "Kohaku",
    "セイナ": "Seina",
    "魔王くん": "Male Tyrant",
    "魔王ちゃん": "Female Tyrant",
}
KR = {
    "아야메": "Ayame",
    "윌로(여름)": "Suntide Willow",
    "윌로": "Willow",
    "코제트": "Cosette",
    "코하쿠": "Kohaku",
    "세이나": "Seina",
    "마왕(남)": "Male Tyrant",
    "마왕(여)": "Female Tyrant",
    "마왕": "Tyrant",
}
