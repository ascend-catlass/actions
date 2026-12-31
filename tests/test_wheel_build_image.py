"""Validate dated local wheel image selection used by the wheel workflow."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.wheel_build_image import (check_matrix, image_reference,
                                       resolve_image_date, validate_image_date)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/wheel_build_image.py'


class WheelBuildImageTests(unittest.TestCase):
    def test_valid_dates_and_real_calendar_days(self):
        for value in ['20261230', '20240229', '20260101']:
            with self.subTest(value=value):
                self.assertEqual(validate_image_date(value), value)
                self.assertEqual(image_reference(value), f'catlass-python-wheelbuild:{value}')

    def test_rejects_bad_format_calendar_dates_and_injection(self):
        for value in [
            '', ' ', '2026-12-30', '2026123', '202612300', 'abcdefgh',
            '20261230\n', '20261230; echo bad', '20261230 || true',
            '${{ inputs.image_date }}', '../20261230', ' 20261230',
            '20260230', '20260229', '20261301', '20260000', '20260100',
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_image_date(value)
                image_reference(value)

    def test_empty_value_derives_today_in_asia_shanghai(self):
        utc_evening = datetime(2026, 12, 29, 16, 30, tzinfo=timezone.utc)
        self.assertEqual(resolve_image_date('', now=utc_evening), '20261230')
        utc_morning = datetime(2026, 12, 29, 15, 59, tzinfo=timezone.utc)
        self.assertEqual(resolve_image_date('', now=utc_morning), '20261229')
        self.assertEqual(resolve_image_date('20261111', now=utc_evening), '20261111')
        self.assertRegex(resolve_image_date(''), r'^[0-9]{8}$')
        for value in ['2026-12-30', '20261230; echo bad', '20260230']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                resolve_image_date(value, now=utc_evening)

    def test_image_reference_and_check_matrix_selection(self):
        selected = check_matrix('20261230', '')
        self.assertEqual(selected['image'], 'catlass-python-wheelbuild:20261230')
        self.assertEqual(selected['image_date'], '20261230')
        matrix = json.loads(selected['check_matrix'])
        self.assertEqual(matrix, {'include': [
            {'target_arch': 'x86_64', 'runner_arch': 'X64'},
            {'target_arch': 'aarch64', 'runner_arch': 'ARM64'},
        ]})
        for arch, runner_arch in [('x86_64', 'X64'), ('aarch64', 'ARM64')]:
            matrix = json.loads(check_matrix('20261230', arch)['check_matrix'])
            self.assertEqual(matrix, {'include': [
                {'target_arch': arch, 'runner_arch': runner_arch},
            ]})
        for arch in ['amd64', 'X64', 'x86_64;echo bad', 'x86_64\n']:
            with self.subTest(arch=arch), self.assertRaises(ValueError):
                check_matrix('20261230', arch)
        with self.assertRaises(ValueError):
            check_matrix('20260230', '')

    def test_cli_writes_select_outputs_and_rejects_invalid_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'output'
            env = dict(os.environ, GITHUB_OUTPUT=str(output),
                       IMAGE_DATE='20261230', TARGET_ARCH='aarch64')
            result = subprocess.run([sys.executable, str(SCRIPT), 'select'],
                                    env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = dict(line.split('=', 1) for line in output.read_text().splitlines())
            self.assertEqual(lines['image'], 'catlass-python-wheelbuild:20261230')
            self.assertEqual(lines['image_date'], '20261230')
            self.assertEqual(json.loads(lines['check_matrix']),
                             {'include': [{'target_arch': 'aarch64', 'runner_arch': 'ARM64'}]})

            for value in ['20261230; echo bad', '20260230', '2026123']:
                bad = Path(tmp) / 'bad'
                result = subprocess.run(
                    [sys.executable, str(SCRIPT), 'select'],
                    env=dict(env, GITHUB_OUTPUT=str(bad), IMAGE_DATE=value),
                    capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(bad.exists())

    def test_cli_date_mode_derives_today_and_validates_explicit_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'date'
            result = subprocess.run([sys.executable, str(SCRIPT), 'date'],
                                    env=dict(os.environ, GITHUB_OUTPUT=str(output), IMAGE_DATE=''),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertRegex(output.read_text().strip(), r'^image_date=[0-9]{8}$')

            output = Path(tmp) / 'explicit'
            result = subprocess.run([sys.executable, str(SCRIPT), 'date'],
                                    env=dict(os.environ, GITHUB_OUTPUT=str(output), IMAGE_DATE='20261230'),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(output.read_text().strip(), 'image_date=20261230')


if __name__ == '__main__':
    unittest.main()
