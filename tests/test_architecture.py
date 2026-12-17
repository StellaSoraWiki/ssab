# SPDX-License-Identifier: CC0-1.0

"""Import rules that keep the pipeline layers apart.

Connectors talk to external services only: they never import the
wiki layer or a pipeline. News pipeline modules never import a
connector (the composition root in main.py registers them) and
never import the wiki write functions; the publisher in core is
the only module that may. Core never imports a pipeline, and
nothing outside one_shots/ imports from one_shots/. Entry points
are limited to an explicit allowlist. These rules run in the test
suite so a layering violation fails the check instead of shipping.
"""

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
WRITE_FUNCTIONS = {"wiki_client", "login_wiki"}


def _imports(path):
    """Return (modules, names) imported by one Python file.

    modules holds every dotted module named by an import statement;
    names maps each from-import module to the names it imports.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = set()
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
            names.setdefault(node.module, set()).update(
                alias.name for alias in node.names
            )
    return modules, names


def _python_files(directory):
    return sorted(directory.rglob("*.py"))


def _write_function_imports(names):
    return names.get("core.wiki", set()) & WRITE_FUNCTIONS


class ConnectorRulesTest(unittest.TestCase):
    def test_connectors_import_no_pipeline_and_no_wiki(self):
        for path in _python_files(ROOT / "connectors"):
            modules, names = _imports(path)
            for module in modules:
                self.assertFalse(
                    module == "pipelines"
                    or module.startswith("pipelines."),
                    f"{path}: connector imports {module}",
                )
                self.assertNotEqual(
                    module,
                    "core.wiki",
                    f"{path}: connector imports core.wiki",
                )
            self.assertNotIn(
                "wiki",
                names.get("core", set()),
                f"{path}: connector imports the wiki module",
            )


class NewsPipelineRulesTest(unittest.TestCase):
    def test_news_modules_import_no_connectors(self):
        for path in _python_files(ROOT / "pipelines" / "news"):
            if path.name == "main.py":
                continue
            modules, _ = _imports(path)
            for module in modules:
                self.assertFalse(
                    module == "connectors"
                    or module.startswith("connectors."),
                    f"{path}: news module imports {module}",
                )

    def test_news_modules_import_no_wiki_write_functions(self):
        for path in _python_files(ROOT / "pipelines" / "news"):
            modules, names = _imports(path)
            self.assertEqual(
                _write_function_imports(names),
                set(),
                f"{path}: news module imports a wiki write function",
            )
            self.assertNotIn(
                "wiki",
                names.get("core", set()),
                f"{path}: news module imports the wiki module",
            )
            self.assertFalse(
                any(
                    module.startswith("core.wiki.")
                    for module in modules
                ),
                f"{path}: news module imports a core.wiki submodule",
            )



class VideosPipelineRulesTest(unittest.TestCase):
    def test_videos_modules_import_no_connectors(self):
        for path in _python_files(ROOT / "pipelines" / "videos"):
            if path.name == "main.py":
                continue
            modules, _ = _imports(path)
            for module in modules:
                self.assertFalse(
                    module == "connectors"
                    or module.startswith("connectors."),
                    f"{path}: videos module imports {module}",
                )

    def test_videos_modules_import_no_wiki_write_functions(self):
        for path in _python_files(ROOT / "pipelines" / "videos"):
            _, names = _imports(path)
            self.assertEqual(
                _write_function_imports(names),
                set(),
                f"{path}: videos module imports a wiki write function",
            )


class StickersPipelineRulesTest(unittest.TestCase):
    def test_sticker_modules_import_no_connectors(self):
        # The legacy uploads island predates the layering and is
        # reference only; the modern modules beside it follow the
        # same rule as news and videos, with main.py as the one
        # composition root that registers connectors
        for path in _python_files(ROOT / "pipelines" / "stickers"):
            if path.name == "main.py":
                continue
            if "uploads" in path.parts or "audit_fix" in path.parts:
                continue
            modules, _ = _imports(path)
            for module in modules:
                self.assertFalse(
                    module == "connectors"
                    or module.startswith("connectors."),
                    f"{path}: sticker module imports {module}",
                )

    def test_sticker_modules_import_no_wiki_write_functions(self):
        for path in _python_files(ROOT / "pipelines" / "stickers"):
            _, names = _imports(path)
            self.assertEqual(
                _write_function_imports(names),
                set(),
                f"{path}: sticker module imports a wiki write function",
            )


class PublisherRulesTest(unittest.TestCase):
    def test_only_the_publisher_writes_through_core_wiki(self):
        areas = [
            ROOT / "connectors",
            ROOT / "core",
            ROOT / "pipelines" / "news",
            ROOT / "pipelines" / "videos",
        ]
        allowed = {ROOT / "core" / "wiki.py", ROOT / "core" / "publisher.py"}
        for area in areas:
            for path in _python_files(area):
                if path in allowed:
                    continue
                _, names = _imports(path)
                self.assertEqual(
                    _write_function_imports(names),
                    set(),
                    f"{path}: only core/publisher.py may import "
                    "wiki write functions",
                )

    def test_remaining_direct_writers_match_the_todo_list(self):
        # The publisher rule is enforced for connectors, core, and
        # the news pipeline by the test above. This test extends it
        # to the posts and stickers pipelines: the todo list names
        # every production file still allowed to import the wiki
        # write functions directly, and it is empty, so any direct
        # writer anywhere in these pipelines fails the suite
        found = set()
        areas = [ROOT / "pipelines" / "posts", ROOT / "pipelines" / "stickers"]
        for area in areas:
            for path in _python_files(area):
                _, names = _imports(path)
                if _write_function_imports(names):
                    found.add(path.relative_to(ROOT).as_posix())
        self.assertEqual(found, DIRECT_WRITERS_TODO)


# Production files that still import the wiki write functions
# directly instead of going through core.publisher. Every pipeline
# has folded onto the publisher, so the list is empty and stays
# empty: a new direct writer fails the suite above
DIRECT_WRITERS_TODO = set()

PRODUCTION_AREAS = (
    ROOT / "connectors",
    ROOT / "core",
    ROOT / "pipelines",
    ROOT / "tools",
)


class OneShotsIsolationTest(unittest.TestCase):
    def test_nothing_outside_one_shots_imports_one_shots(self):
        for area in PRODUCTION_AREAS:
            for path in _python_files(area):
                modules, _ = _imports(path)
                for module in modules:
                    self.assertFalse(
                        module == "one_shots"
                        or module.startswith("one_shots."),
                        f"{path}: production code imports {module}",
                    )


class CoreLayerTest(unittest.TestCase):
    def test_core_imports_no_pipelines(self):
        for path in _python_files(ROOT / "core"):
            modules, _ = _imports(path)
            for module in modules:
                self.assertFalse(
                    module == "pipelines" or module.startswith("pipelines."),
                    f"{path}: core imports {module}",
                )


def _has_main_guard(path):
    """Return whether a file ends in a top-level __main__ guard."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if (
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "__name__"
            and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq)
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__"
        ):
            return True
    return False


# Every production file that may run as a script. Adding an entry
# point means adding its path here deliberately; the sandbox scripts
# in one_shots/ are entry points by design and stay out of this list
ENTRY_POINTS = {
    "core/migrate_storage.py",
    "pipelines/news/main.py",
    "pipelines/videos/main.py",
    "pipelines/posts/cn/cn_step2_hunt_bilibili.py",
    "pipelines/posts/cn/cn_step3_match_prep.py",
    "pipelines/posts/cn/cn_step5_apply.py",
    "pipelines/posts/odyssey/step1_inventory.py",
    "pipelines/posts/odyssey/step2_hunt.py",
    "pipelines/posts/odyssey/step3_match.py",
    "pipelines/posts/odyssey/step4_plan.py",
    "pipelines/posts/odyssey/step5_apply.py",
    "pipelines/posts/smp/smp_step1_inventory.py",
    "pipelines/posts/smp/smp_step2_hunt.py",
    "pipelines/posts/smp/smp_step2b_timeline.py",
    "pipelines/posts/smp/smp_step2c_windows.py",
    "pipelines/posts/smp/smp_step2d_extra.py",
    "pipelines/posts/smp/smp_step3b_wiki_evidence.py",
    "pipelines/posts/smp/smp_step4_plan.py",
    "pipelines/posts/smp/smp_step5_apply.py",
    "pipelines/posts/smp/smp_step6_verify.py",
    "pipelines/posts/tracker/grok_ingest.py",
    "pipelines/posts/tracker/tracker_main.py",
    "pipelines/stickers/characters.py",
    "pipelines/stickers/main.py",
    "pipelines/stickers/audit_fix/main.py",
    "pipelines/stickers/audit_fix/step1_sweep.py",
    "pipelines/stickers/audit_fix/step2_plan.py",
    "pipelines/stickers/audit_fix/step3_apply.py",
    "pipelines/stickers/uploads/match.py",
    "pipelines/stickers/uploads/match_pack.py",
    "pipelines/stickers/uploads/sheets.py",
    "pipelines/stickers/uploads/upload_main.py",
    "tools/sigmatch/generate_whash_goldens.py",
    "tools/source_registry.py",
    "tools/style-guides/refresh_google_styleguides.py",
}


class EntryPointsTest(unittest.TestCase):
    def test_entry_points_match_the_allowlist(self):
        found = set()
        for area in PRODUCTION_AREAS:
            for path in _python_files(area):
                if _has_main_guard(path):
                    found.add(path.relative_to(ROOT).as_posix())
        self.assertEqual(found, ENTRY_POINTS)


if __name__ == "__main__":
    unittest.main()
