# SPDX-License-Identifier: CC0-1.0

"""Verify operator settings and feature switches without network access."""

import compileall
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from dotenv import dotenv_values

from core.config import ROOT, load_flags, load_local_config


class ConfigTest(unittest.TestCase):

    def test_shipped_flags(self):
        files = sorted((ROOT / "flags").rglob("*.yaml"))
        areas = {
            path.relative_to(ROOT / "flags").with_suffix("").as_posix()
            for path in files
        }
        # Connector areas grow with `just add-connector`; the fixed
        # areas must all ship, and every shipped file must load
        self.assertLessEqual(
            {
                "core/common",
                "core/sigmatch",
                "connectors/bilibili",
                "connectors/pacchi",
                "sources/posts",
                "sources/stickers",
                "sources/news",
            },
            areas,
        )
        with patch.dict(os.environ, {"SSAB_FLAGS_DIR": ""}):
            for area in sorted(areas):
                with self.subTest(area=area):
                    settings = load_flags(area)
                    self.assertTrue(settings)
                    for switch, enabled in settings.get("switches", {}).items():
                        self.assertIs(enabled, True, switch)

    def test_partial_override(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sources" / "posts.yaml"
            path.parent.mkdir(parents=True)
            path.write_text(
                "switches:\n  timeline: false\nmatch:\n  margin: 12\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"SSAB_FLAGS_DIR": directory}):
                settings = load_flags("sources/posts")
                self.assertIs(settings["switches"]["timeline"], False)
                self.assertIs(settings["switches"]["search"], True)
                self.assertEqual(settings["match"]["margin"], 12)
                self.assertGreater(settings["match"]["window_hours"], 0)
                self.assertTrue(load_flags("core/common"))
            path.write_text('switches:\n  timeline: "false"\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "must be a boolean"):
                load_flags("sources/posts", override_dir=directory)

    def test_tracker_switch_stops_entry_point(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sources" / "posts.yaml"
            path.parent.mkdir(parents=True)
            path.write_text("switches:\n  tracker: false\n", encoding="utf-8")
            self.run_python(
                "-c",
                "from unittest.mock import patch\n"
                "from pipelines.posts.tracker import tracker_main\n"
                'with patch.object(tracker_main, "load_pool_files", '
                'side_effect=AssertionError("tracker started")):\n'
                "    tracker_main.main()",
                SSAB_FLAGS_DIR=directory,
            )

    def test_local_config_and_shell_precedence(self):
        template = dotenv_values(ROOT / ".env.example")
        self.assertIn("PYWIKIBOT_DIR", template)
        self.assertIn("WIKI_BOT_PASSWORD_NAME", template)
        self.assertTrue(all(value == "" for value in template.values()))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text(
                "PACCHI_BASE=https://feed.example.invalid\n"
                "WIKI_USERNAME=Example\n"
                "PYWIKIBOT_DIR=/operator/settings\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"WIKI_USERNAME": "Shell"}, clear=True):
                load_local_config(path)
                self.assertEqual(os.environ["WIKI_USERNAME"], "Shell")
                self.assertEqual(
                    os.environ["PACCHI_BASE"], "https://feed.example.invalid"
                )
                self.assertEqual(os.environ["PYWIKIBOT_DIR"], "/operator/settings")

    def test_client_modules_have_no_operator_defaults(self):
        keys = (
            "WIKI_API",
            "WIKI_USERNAME",
            "USER_AGENT",
            "PACCHI_BASE",
            "BILIBILI_MID",
            "X_ACCOUNT_EN",
            "X_ACCOUNT_JP",
            "X_ACCOUNT_KR",
        )
        self.run_python(
            "-c",
            "from connectors import bilibili, pacchi\n"
            "from core import http, wiki\n"
            "assert not any((wiki.API, wiki.WIKI_USERNAME, http.UA, "
            "pacchi.PACCHI, bilibili.MID, *pacchi.ACCOUNTS.values()))",
            **dict.fromkeys(keys, ""),
        )

    def test_pywikibot_uses_operator_settings(self):
        self.run_python(
            "-c",
            "from pywikibot import config\n"
            "assert config.family_files[config.family] == "
            '"https://wiki.example.invalid/w/api.php"\n'
            'assert config.usernames[config.family][config.mylang] == "Example"\n'
            "assert config.password_file is None",
            PYWIKIBOT_DIR=str(ROOT),
            PYWIKIBOT_NO_USER_CONFIG="0",
            WIKI_API="https://wiki.example.invalid/w/api.php",
            WIKI_USERNAME="Example",
            WIKI_BOT_PASSWORD="example",
            USER_AGENT="ssab/1.0 (https://contact.example.invalid)",
        )

    def test_compile_and_import_modules(self):
        modules = []
        for name in ("connectors", "core", "pipelines"):
            self.assertTrue(compileall.compile_dir(ROOT / name, quiet=2))
            modules.extend(
                ".".join(path.relative_to(ROOT).with_suffix("").parts)
                for path in sorted((ROOT / name).rglob("*.py"))
                if path.stem != "__init__"
            )
        self.run_python("-c", "\n".join(f"import {name}" for name in modules))

    def test_cn_apply_imports_without_scraper_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connectors" / "bilibili.yaml"
            path.parent.mkdir(parents=True)
            path.write_text("obsolete_setting: true\n", encoding="utf-8")
            self.run_python(
                "-c",
                "from pipelines.posts.cn import cn_step5_apply",
                SSAB_FLAGS_DIR=directory,
            )

    def test_wiki_writes_switch_enforces_dry_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sources" / "posts.yaml"
            path.parent.mkdir(parents=True)
            path.write_text("switches:\n  wiki_writes: false\n", encoding="utf-8")
            self.run_python(
                "-c",
                """
import sys
from unittest.mock import patch

from pipelines.news import main as news
from pipelines.posts.cn import cn_step5_apply as cn
from pipelines.posts.odyssey import step5_apply as odyssey
from pipelines.stickers.audit_fix import step3_apply as audit
from pipelines.stickers.uploads import upload_main as upload

assert cn.DRY and odyssey.DRY
with patch.object(news, 'Publisher') as publisher:
    assert news.stage_apply() == 0
    publisher.assert_not_called()
with patch.object(audit, 'Publisher') as publisher:
    audit.main()
    publisher.assert_not_called()
with (patch.object(upload, 'Publisher') as publisher,
      patch.object(upload.importlib, 'import_module'),
      patch.object(upload, 'build_plan', return_value=[]) as build):
    sys.argv = ['upload_main.py', '17']
    upload.main()
    build.assert_called_once()
    publisher.assert_not_called()
""",
                SSAB_FLAGS_DIR=directory,
            )

    def test_cn_apply_uses_operator_data_and_cache(self):
        self.run_python(
            "-c",
            """
from pathlib import Path
from unittest.mock import patch

from pipelines.posts.cn import cn_step5_apply as apply
from core.media import CACHE
from core.storage import DATA, load_json, save_json

assert DATA == Path('custom-data') and CACHE == Path('custom-cache')
save_json('cn_match.json', {'rows': []})
save_json('cn_posts_bilibili.json', {'CN': []})
save_json('smp_plan.json', {'en_page_edits': [], 'moves': [], 'uploads': []})
save_json('odyssey_plan.json', {'en_page_edits': [], 'uploads': []})
save_json('tracker_report.json', {'processed': []})
assert apply.build_plan() == load_json('cn_plan.json')
assert (DATA / 'cn_plan.json').is_file()
assert apply.load_state() == {'uploads': {}, 'edits': {}}
state = {'uploads': {'test': 'done'}, 'edits': {}}
apply.save_state(state)
assert (DATA / 'cn_apply_state.json').is_file()
assert apply.load_state() == state

def download(args, **kwargs):
    assert CACHE.is_dir()
    assert Path(args[args.index('-o') + 1]) == CACHE / 'img_test.png'
    (CACHE / 'img_test.png').write_bytes(b'image')
    return type('Result', (), {'returncode': 0})()

with patch.object(apply.subprocess, 'run', side_effect=download) as run:
    for _ in range(2):
        assert Path(apply.media_path('https://media.example.invalid/test.png')) == CACHE / 'img_test.png'
    run.assert_called_once()
assert not Path('data').exists() and not Path('cache').exists()
""",
            SSAB_DATA="custom-data",
            SSAB_CACHE="custom-cache",
        )

    def test_tracker_keeps_cn_link_when_filling_late_counterpart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "connectors" / "bilibili.yaml"
            path.parent.mkdir(parents=True)
            path.write_text(
                "post_base: https://mirror.example.invalid/posts/\n",
                encoding="utf-8",
            )
            self.run_python(
                "-c",
                """
from pipelines.posts.tracker import tracker_main as tracker

for link, cn_url in (
    ('https://legacy.example.invalid/1 中文', 'https://legacy.example.invalid/1'),
    ('https://legacy.example.invalid/2 CN', 'https://legacy.example.invalid/2'),
    ('https://www.bilibili.com/opus/3', 'https://www.bilibili.com/opus/3'),
    ('https://bilibili.com/opus/4 source', 'https://bilibili.com/opus/4'),
    ('https://mirror.example.invalid/posts/5', 'https://mirror.example.invalid/posts/5'),
):
    block = ['|[https://example.invalid/status/6 EN] [' + link + ']']
    links = tracker.block_links(block)
    assert links['CN'] == cn_url, link
    links['JP'] = 'https://example.invalid/status/7'
    updated = tracker.rebuild_block(block, links)
    assert tracker.block_links(updated) == links, updated
""",
                SSAB_FLAGS_DIR=directory,
            )

    def test_tracker_en_only_with_persisted_counterparts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sources" / "posts.yaml"
            path.parent.mkdir(parents=True)
            path.write_text(
                "languages: [EN]\nswitches:\n  wiki_writes: false\n"
                "  timeline: false\n",
                encoding="utf-8",
            )
            bilibili_path = Path(directory) / "connectors" / "bilibili.yaml"
            bilibili_path.parent.mkdir(parents=True)
            bilibili_path.write_text("poll_enabled: false\n", encoding="utf-8")
            pacchi_path = Path(directory) / "connectors" / "pacchi.yaml"
            pacchi_path.write_text("poll_enabled: true\n", encoding="utf-8")
            self.run_python(
                "-c",
                """
from unittest.mock import patch
from connectors import pacchi as pacchi_connector
from pipelines.posts.tracker import tracker_main as tracker
from core.storage import load_json, save_json

en = dict(id='1', timestamp_ms=1, date_utc='2026-01-01', text='Episode 1:',
          url='https://example.invalid/status/1', images=['test.png'], videos=[])
jp = dict(en, id='2')
kr = dict(en, id='3')
searches = {'searches': {'old': {'EN': [en], 'JP': [jp], 'KR': [kr]}}}
save_json('smp_posts_search.json', searches)
save_json('odyssey_posts.json', {'JP': [jp], 'KR': [kr]})
for name in ('smp_match.json', 'odyssey_match.json', 'smp_plan.json'):
    save_json(name, {'rows': []})

polled = []
def fake_poll(source_key, source, state, **kwargs):
    polled.append(source['language'])
    return [], {}

with (patch.object(pacchi_connector, 'poll', fake_poll),
      patch.object(tracker, 'live_wikitext', return_value=None),
      patch.object(tracker, 'classify_post', return_value='Stella Odyssey'),
      patch.object(tracker, '_img_path', return_value='test.png'),
      patch.object(tracker, 'extract_title', return_value=(None, None)) as title,
      patch.object(tracker, 'match_counterpart') as match):
    assert tracker.main() == 0
    assert polled and set(polled) == {'EN'}
    title.assert_called_once()
    match.assert_not_called()
assert load_json('smp_posts_search.json')['searches']['old'] == searches['searches']['old']
assert load_json('odyssey_posts.json')['JP'] == [jp]
""",
                SSAB_FLAGS_DIR=directory,
                SSAB_DATA=str(Path(directory) / "data"),
            )

    @unittest.skipUnless(shutil.which("go"), "Go is required for the CLI check")
    def test_sigmatch_disabled_command_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "core" / "sigmatch.yaml"
            path.parent.mkdir(parents=True)
            path.write_text("switches:\n  match: false\n", encoding="utf-8")
            result = subprocess.run(
                ["go", "run", ".", "match"],
                cwd=ROOT / "tools" / "sigmatch",
                env={**os.environ, "SSAB_FLAGS_DIR": directory},
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("sigmatch: match is disabled", result.stderr)

    def run_python(self, *args, **overrides):
        env = {**os.environ, "SSAB_FLAGS_DIR": "", "PYTHONPATH": str(ROOT), **overrides}
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, *args],
                cwd=directory,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
