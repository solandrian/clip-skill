"""CLI contract and real local-media workflow checks."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CLITests(unittest.TestCase):
    def run_cli(self, *args, module=False):
        entry = ['-m', 'clip_skill'] if module else [str(ROOT / 'scripts' / 'clip.py')]
        return subprocess.run([sys.executable, *entry, *map(str, args)], cwd=ROOT, capture_output=True, text=True, timeout=120)

    def test_errors_are_json_on_stderr_for_script_and_module(self):
        for module in (False, True):
            with self.subTest(module=module):
                result = self.run_cli('context', '--project', 'nonexistent-fixture-project', module=module)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
                self.assertTrue(result.stderr.startswith('{'), result.stderr)
                self.assertFalse(json.loads(result.stderr)['ok'])
        bad = self.run_cli('generate')
        self.assertNotEqual(bad.returncode, 0)
        self.assertFalse(json.loads(bad.stderr)['ok'])

    def test_all_contract_commands_dispatch_with_explicit_arguments(self):
        import contextlib
        import io
        import types
        from unittest.mock import patch
        from clip_skill import cli, core
        cases = [
            (['doctor'], None),
            (['init', 'source.mp4', '--project', 'project', '--captions', 'input.srt', '--caption-mode', 'manual', '--title', 'Title', '--credit', 'Creator', '--language', 'en'], 'init_project'),
            (['context', '--project', 'project', '--start', '1', '--end', '5', '--max-chars', '20', '--offset', '3'], 'context'),
            (['survey', '--project', 'project', '--candidates', 'survey.json'], 'import_survey'),
            (['preview', '--project', 'project', '--id', 'moment-01'], 'preview'),
            (['select', '--project', 'project', '--ids', 'moment-01', 'moment-02', '--user-choice', 'Both please'], 'select'),
            (['generate', '--project', 'project', '--preset', 'original', '--font', 'font.ttf', '--width', '320', '--height', '480', '--fps', '25', '--threads', '1', '--timeout', '60'], 'generate'),
            (['verify', 'clip.mp4', '--expected-duration', '2'], None),
            (['status', '--project', 'project'], 'status'),
        ]
        backend = types.SimpleNamespace(doctor=lambda: {'ok': True}, verify_video=lambda path, **kwargs: {'ok': True})
        for argv, method in cases:
            with self.subTest(command=argv[0]), contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err, patch.object(core, '_rendering', return_value=backend):
                if method:
                    with patch.object(core, method, return_value={'ok': True}) as called:
                        result = cli.main(argv)
                        self.assertTrue(called.called, err.getvalue())
                else:
                    result = cli.main(argv)
                self.assertEqual(result, 0, err.getvalue())
                self.assertTrue(json.loads(out.getvalue())['ok'])


if __name__ == '__main__':
    unittest.main()
