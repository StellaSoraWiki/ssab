# SPDX-License-Identifier: CC0-1.0

"""Tests for the shared --apply command-line parsing."""

import contextlib
import io
import unittest

from core.cli import apply_parser, writes_enabled


class ApplyParserTest(unittest.TestCase):
    def parse(self, argv):
        return apply_parser("Test entry point").parse_args(argv)

    def test_plan_by_default(self):
        self.assertFalse(self.parse([]).apply)

    def test_apply_flag(self):
        self.assertTrue(self.parse(["--apply"]).apply)

    def test_unknown_argument_is_an_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                self.parse(["--dry-run"])
        self.assertNotEqual(caught.exception.code, 0)

    def test_help_exits_cleanly(self):
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                self.parse(["--help"])
        self.assertEqual(caught.exception.code, 0)

    def test_kill_switch_overrides_apply(self):
        args = self.parse(["--apply"])
        self.assertTrue(writes_enabled(args, True))
        self.assertFalse(writes_enabled(args, False))
        self.assertFalse(writes_enabled(self.parse([]), True))


if __name__ == "__main__":
    unittest.main()
