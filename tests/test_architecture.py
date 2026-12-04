"""Import rules that keep the pipeline layers apart.

Connectors talk to external services only: they never import the
wiki layer or a pipeline. News pipeline modules never import a
connector (the composition root in main.py registers them) and
never import the wiki write functions; the publisher in core is
the only module that may. These rules run in the test suite so a
layering violation fails the check instead of shipping.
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


class PublisherRulesTest(unittest.TestCase):
    def test_only_the_publisher_writes_through_core_wiki(self):
        areas = [ROOT / "connectors", ROOT / "core", ROOT / "pipelines" / "news"]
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


if __name__ == "__main__":
    unittest.main()
