"""Offline regression: displaying usage must not require optional thresholds."""
import argparse
import io
import sqlite3
import tomllib
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from proctor import commands as cli, db


class UsageDisplayTests(unittest.TestCase):
    def test_shipped_and_default_thresholds(self):
        template = Path(__file__).resolve().parents[1] / 'config/settings.toml'
        with closing(sqlite3.connect(':memory:')) as conn:
            conn.row_factory = sqlite3.Row
            db.init(conn)
            settings = tomllib.loads(template.read_text())
            for enabled, expected in [(False, 'quota guard: off'), (True, '5h ≥ 85% or 7d ≥ 90%')]:
                settings['quota'] = {'enabled': enabled}
                buf = io.StringIO()
                with self.subTest(enabled=enabled), patch.object(cli, 'load_settings', return_value=settings), redirect_stdout(buf):
                    cli.cmd_usage(argparse.Namespace(json=False), conn)
                    self.assertIn(expected, buf.getvalue())
