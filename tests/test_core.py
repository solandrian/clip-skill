"""Workflow state and validation tests, independent of the rendering backend."""
import importlib
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch


def core_module(test):
    try:
        return importlib.import_module('clip_skill.core')
    except ModuleNotFoundError:
        test.fail('core workflow has not been implemented')


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        punctuation = ":'" if os.name != 'nt' else "'"
        self.source = self.root / f"source ü{punctuation} clip.mp4"
        self.source.write_bytes(b'fixture video')
        self.project = self.root / f"project ü{punctuation} folder"

    def initialize(self, captions=None):
        core = core_module(self)
        backend = types.SimpleNamespace(probe=lambda path: {'duration': 20.0, 'width': 320, 'height': 180, 'has_audio': False})
        with patch.object(core, '_rendering', return_value=backend):
            result = core.init_project(str(self.source), self.project, captions=captions)
        return core, result

    def survey_payload(self):
        return {'survey_notes': 'Full transcript reviewed; visuals and audio not reviewed.', 'candidates': [
            {'id': 'moment-01', 'rank': 1, 'start': 1, 'end': 4, 'title': 'A premise', 'hook': 'What could happen?', 'reason': 'Setup and payoff form a complete scene.', 'review': {'basis': ['transcript'], 'visual': 'not_performed', 'audio': 'not_performed'}},
            {'id': 'moment-02', 'rank': 2, 'start': 8, 'end': 10, 'title': 'Another premise', 'hook': 'A different question', 'reason': 'A second self-contained scene.', 'review': {'basis': ['transcript'], 'visual': 'not_performed', 'audio': 'not_performed'}},
        ]}

    def import_survey(self, core, payload=None):
        path = self.root / 'survey.json'
        path.write_text(json.dumps(self.survey_payload() if payload is None else payload), encoding='utf-8')
        return core.import_survey(self.project, path)

    def test_init_local_persists_source_fingerprint_and_explicit_empty_transcript(self):
        core, result = self.initialize()
        project = json.loads((self.project / 'project.json').read_text())
        self.assertEqual(project['schema_version'], 1)
        self.assertEqual(project['source']['path'], str(self.source.resolve()))
        self.assertEqual(project['source']['fingerprint']['size'], self.source.stat().st_size)
        self.assertEqual(project['source']['duration'], 20.0)
        self.assertEqual(json.loads((self.project / 'transcript.json').read_text()), [])
        self.assertTrue((self.project / 'transcript.txt').exists())
        self.assertEqual(result['state'], 'needs_survey')
        self.assertFalse((self.project / 'selection.json').exists())
        with self.assertRaisesRegex(ValueError, 'empty|exist'):
            self.initialize()

    def test_context_reports_truncation_and_resumable_character_offset(self):
        captions = self.root / 'captions.json'
        captions.write_text(json.dumps([{'start': 0, 'end': 5, 'text': 'x' * 150}, {'start': 6, 'end': 8, 'text': 'Last line'}]))
        core, _ = self.initialize(captions)
        self.assertTrue(hasattr(core, 'context'), 'context is not implemented')
        page = core.context(self.project, max_chars=40)
        chunks = [page['text']]
        self.assertTrue(page['truncated'])
        while page['truncated']:
            page = core.context(self.project, max_chars=40, offset=page['next_offset'])
            chunks.append(page['text'])
        full = core.context(self.project, max_chars=1000)
        self.assertEqual(''.join(chunks), full['text'])
        self.assertIn('Last line', full['text'])
        self.assertFalse(full['truncated'])
        self.assertEqual(core.context(self.project, start=5, end=9)['segments_total'], 1)
        with self.assertRaises(ValueError):
            core.context(self.project, max_chars=0)

    def test_survey_import_canonicalizes_ranked_moments_without_rendering(self):
        core, _ = self.initialize()
        self.assertTrue(hasattr(core, 'import_survey'), 'survey import is not implemented')
        payload = self.survey_payload()
        payload['candidates'].reverse()
        with patch.object(core, '_rendering', side_effect=AssertionError('must not render')):
            result = self.import_survey(core, payload)
        stored = json.loads((self.project / 'candidates.json').read_text())
        self.assertEqual([c['rank'] for c in stored['candidates']], [1, 2])
        self.assertEqual(result['state'], 'pending_user_choice')
        self.assertIn('What could happen?', (self.project / 'candidates.md').read_text())
        self.assertFalse((self.project / 'selection.json').exists())
        self.assertFalse((self.project / 'renders').exists())

    def test_survey_rejects_unsafe_ids_invalid_ranks_times_and_shapes(self):
        core, _ = self.initialize()
        mutations = [
            ('id', '../escape'), ('id', 'CON'), ('id', 'a:b'), ('id', ''),
            ('rank', 4), ('rank', True), ('start', float('nan')), ('start', float('inf')),
            ('start', -1), ('start', True), ('end', 30), ('end', 1),
            ('title', ''), ('hook', ['not text']), ('reason', None), ('review', {}),
            ('review', {'basis': [], 'visual': 'not_performed', 'audio': 'not_performed'}),
        ]
        for key, value in mutations:
            payload = self.survey_payload()
            payload['candidates'][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.import_survey(core, payload)
        for payload in [{}, {'survey_notes': '', 'candidates': []}, {'survey_notes': 'scope', 'candidates': 'bad'}]:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.import_survey(core, payload)
        payload = self.survey_payload()
        payload['candidates'][1]['id'] = 'moment-01'
        with self.assertRaises(ValueError):
            self.import_survey(core, payload)

    def test_generation_stops_until_nonempty_explicit_user_choice_is_recorded(self):
        core, _ = self.initialize()
        self.import_survey(core)
        self.assertTrue(hasattr(core, 'generate'), 'generation gate is not implemented')
        with patch.object(core, '_rendering', side_effect=AssertionError('gate must precede renderer')):
            with self.assertRaisesRegex(ValueError, 'choice|selection'):
                core.generate(self.project)
            for ids, text in [([], 'one'), (['moment-01'], ' '), (['missing'], 'one'), (['moment-01', 'moment-01'], 'one')]:
                with self.subTest(ids=ids, text=text), self.assertRaises(ValueError):
                    core.select(self.project, ids, text)
            selection = core.select(self.project, ['moment-02'], 'Please use moment two')
        self.assertEqual(selection['selected_ids'], ['moment-02'])
        self.assertEqual(selection['user_choice'], 'Please use moment two')
        self.assertEqual(len(selection['candidate_digest']), 64)
        self.assertTrue(selection['selected_at'])
        self.assertFalse((self.project / 'renders').exists())

    def test_generation_rechecks_source_fingerprint_and_survey_digest(self):
        core, _ = self.initialize()
        self.import_survey(core)
        core.select(self.project, ['moment-01'], 'One please')
        with patch.object(core, '_rendering', side_effect=AssertionError('stale inputs must not render')):
            payload = json.loads((self.project / 'candidates.json').read_text())
            payload['candidates'][0]['hook'] = 'Changed hook'
            (self.project / 'candidates.json').write_text(json.dumps(payload))
            with self.assertRaisesRegex(ValueError, 'Stale|changed'):
                core.generate(self.project)
            self.import_survey(core)
            self.assertFalse((self.project / 'selection.json').exists())
            core.select(self.project, ['moment-01'], 'Use revised survey one')
            self.source.write_bytes(b'changed source')
            with self.assertRaisesRegex(ValueError, 'fingerprint|changed|source'):
                core.generate(self.project)

    def test_generation_uses_unique_dirs_and_per_clip_manifests_preserving_previous_renders(self):
        core, _ = self.initialize()
        self.import_survey(core)
        core.select(self.project, ['moment-01', 'moment-02'], 'Both please')
        def render(project, candidate, output_dir, **settings):
            self.assertEqual(project['source']['path'], str(self.source.resolve()))
            output = output_dir / 'video.mp4'
            output.write_bytes(candidate['id'].encode())
            return {'output': str(output), 'settings': settings, 'verification': {'ok': True}}
        with patch.object(core, '_rendering', return_value=types.SimpleNamespace(render=render)):
            first = core.generate(self.project, preset='original')
            before = {p: p.read_bytes() for p in self.project.glob('renders/*/*') if p.is_file()}
            second = core.generate(self.project, preset='original')
        self.assertTrue(first['ok'])
        self.assertEqual(len(first['results']), 2)
        self.assertEqual(len(second['results']), 2)
        self.assertEqual(len(list(self.project.glob('renders/*'))), 4)
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)
        for result in first['results']:
            manifest = json.loads(Path(result['manifest']).read_text())
            self.assertEqual(manifest['status'], 'completed')
            self.assertEqual(manifest['selection']['user_choice'], 'Both please')
            self.assertEqual(manifest['candidate']['id'], result['candidate_id'])

    def test_partial_generation_preserves_failure_logs_and_reports_not_complete(self):
        core, _ = self.initialize()
        self.import_survey(core)
        core.select(self.project, ['moment-01', 'moment-02'], 'Both please')
        def render(project, candidate, output_dir, **settings):
            (output_dir / 'render.log').write_text('diagnostic details')
            if candidate['id'] == 'moment-01':
                raise RuntimeError('decoder failed')
            (output_dir / 'video.mp4').write_bytes(b'unit fixture')
            return {'output': str(output_dir / 'video.mp4'), 'settings': settings, 'verification': {'ok': True}}
        with patch.object(core, '_rendering', return_value=types.SimpleNamespace(render=render)):
            result = core.generate(self.project)
        self.assertFalse(result['ok'])
        self.assertEqual(result['state'], 'partial_failure')
        self.assertEqual([item['status'] for item in result['results']], ['failed', 'completed'])
        failed = Path(result['results'][0]['manifest'])
        self.assertEqual(json.loads(failed.read_text())['status'], 'failed')
        self.assertIn('diagnostic details', (failed.parent / 'render.log').read_text())

    def test_status_and_preview_never_select_or_render(self):
        core, _ = self.initialize()
        self.assertTrue(hasattr(core, 'status'), 'status is not implemented')
        self.assertEqual(core.status(self.project)['state'], 'needs_survey')
        self.import_survey(core)
        self.assertEqual(core.status(self.project)['state'], 'pending_user_choice')
        def preview(data, candidate, output_dir):
            image = output_dir / 'frame.jpg'
            image.write_bytes(b'unit fixture')
            return {'files': [str(image)], 'source_times': [candidate['start']]}
        with patch.object(core, '_rendering', return_value=types.SimpleNamespace(preview=preview)):
            result = core.preview(self.project, 'moment-02')
            second = core.preview(self.project, 'moment-02')
        self.assertNotEqual(result['files'], second['files'])
        self.assertEqual(result['source_times'], [8.0])
        self.assertEqual(core.status(self.project)['state'], 'pending_user_choice')
        core.select(self.project, ['moment-01'], 'One please')
        self.assertEqual(core.status(self.project)['state'], 'ready_to_generate')
        self.assertFalse((self.project / 'renders').exists())
        with self.assertRaises(ValueError):
            core.preview(self.project, '../escape')

    def test_project_validation_rejects_unsafe_or_malformed_persisted_metadata(self):
        core, _ = self.initialize()
        path = self.project / 'project.json'
        original = json.loads(path.read_text())
        for key, value in [('path', 'https://example.invalid/video'), ('path', 'relative.mp4'), ('duration', float('inf')), ('duration', 0), ('width', True), ('height', 0), ('has_audio', 'yes'), ('fingerprint', {}), ('kind', 'exec')]:
            payload = json.loads(json.dumps(original))
            payload['source'][key] = value
            path.write_text(json.dumps(payload))
            with self.subTest(key=key), self.assertRaises(ValueError):
                core.load_project(self.project)
        path.write_text(json.dumps(original))
        outside = self.root / 'outside'
        outside.mkdir()
        try:
            (self.project / 'renders').symlink_to(outside, target_is_directory=True)
        except OSError:
            if os.name == 'nt':
                self.skipTest('Windows symlink creation requires Developer Mode or suitable privileges')
            raise
        self.import_survey(core)
        core.select(self.project, ['moment-01'], 'one')
        with patch.object(core, '_rendering', return_value=types.SimpleNamespace()), self.assertRaisesRegex(ValueError, 'symlink|outside'):
            core.generate(self.project)
        self.assertEqual(list(outside.iterdir()), [])

    def test_url_ingestion_uses_safe_optional_downloader_and_retains_logs(self):
        core = core_module(self)
        url = 'https://example.invalid/watch?v=fixture&x=$(untrusted)'
        calls = []
        def run(argv, **kwargs):
            calls.append((argv, kwargs))
            project = self.project
            (project / 'source.mp4').write_bytes(b'downloaded fixture')
            (project / 'download-path.txt').write_text(str(project / 'source.mp4') + '\n')
            (project / 'source.info.json').write_text(json.dumps({'title': 'Example source', 'uploader': 'Example creator'}))
            kwargs['stdout'].write('download diagnostic\n')
            return types.SimpleNamespace(returncode=0)
        backend = types.SimpleNamespace(probe=lambda path: {'duration': 20, 'width': 320, 'height': 180, 'has_audio': True})
        with patch.object(core, '_rendering', return_value=backend), patch('shutil.which', return_value='yt-dlp'), patch('subprocess.run', side_effect=run):
            core.init_project(url, self.project)
        argv, kwargs = calls[0]
        self.assertIn('--ignore-config', argv)
        self.assertIn('--no-playlist', argv)
        self.assertEqual(argv[-2:], ['--', url])
        self.assertIs(kwargs['shell'], False)
        self.assertNotIn('--exec', argv)
        self.assertIn('download diagnostic', (self.project / 'download.log').read_text())
        self.assertEqual(core.load_project(self.project)['source']['kind'], 'url')
        self.assertEqual(core.load_project(self.project)['source']['title'], 'Example source')
        failed_project = self.root / 'failed-download'
        with patch('shutil.which', return_value='yt-dlp'), patch('subprocess.run', return_value=types.SimpleNamespace(returncode=1)):
            with self.assertRaisesRegex(RuntimeError, 'download|extract'):
                core.init_project(url, failed_project)
        self.assertTrue((failed_project / 'download.log').exists())
        self.assertFalse((failed_project / 'project.json').exists())

    def test_url_metadata_normalizes_invalid_titles_and_credits_before_persisting(self):
        core = core_module(self)
        backend = types.SimpleNamespace(probe=lambda path: {'duration': 20, 'width': 320, 'height': 180, 'has_audio': True})
        for field in ('title', 'uploader'):
            for index, value in enumerate((None, 7, False, [], {}, 'bad\x00text')):
                with self.subTest(field=field, value=value):
                    metadata = {'title': 'Metadata title', 'uploader': 'Metadata creator', field: value}
                    project = self.root / f'{field}-{index}'
                    with patch.object(core, '_download', return_value=(self.source, metadata, None)), \
                            patch.object(core, '_rendering', return_value=backend):
                        core.init_project('https://example.invalid/video', project)
                    data = core.load_project(project)
                    self.assertEqual(data['source']['title'], self.source.stem if field == 'title' else 'Metadata title')
                    self.assertEqual(data['source']['credit'], '' if field == 'uploader' else 'Metadata creator')
                    self.assertEqual(core.status(project)['state'], 'needs_survey')

    def test_url_metadata_preserves_valid_user_title_and_credit_overrides(self):
        core = core_module(self)
        backend = types.SimpleNamespace(probe=lambda path: {'duration': 20, 'width': 320, 'height': 180, 'has_audio': True})
        for index, (title, credit) in enumerate((('Chosen title', 'Chosen credit'), ('', ''),
                                                ('  Keep title spacing  ', '  Keep credit spacing  '))):
            with self.subTest(title=title, credit=credit):
                project = self.root / f'override-{index}'
                with patch.object(core, '_download', return_value=(self.source, {'title': None, 'uploader': {}}, None)), \
                        patch.object(core, '_rendering', return_value=backend):
                    core.init_project('https://example.invalid/video', project, title=title, credit=credit)
                source = core.load_project(project)['source']
                self.assertEqual(source['title'], title)
                self.assertEqual(source['credit'], credit)

    def test_init_validates_options_before_downloading_or_writing(self):
        core = core_module(self)
        for options in [{'caption_mode': 'invalid'}, {'language': '--exec=untrusted'}, {'title': 7}, {'credit': '\x00'}]:
            with self.subTest(options=options), patch('subprocess.run', side_effect=AssertionError('must reject first')):
                with self.assertRaises(ValueError):
                    core.init_project('https://example.invalid/video', self.project, **options)
            self.assertFalse((self.project / 'project.json').exists())
        with patch('shutil.which', return_value=None), patch('importlib.util.find_spec', return_value=None), patch('subprocess.run', side_effect=AssertionError('must not install')):
            with self.assertRaisesRegex(RuntimeError, 'yt-dlp'):
                core.init_project('https://example.invalid/video', self.project)

    def test_invalid_generation_options_fail_before_creating_render_directory(self):
        core, _ = self.initialize()
        self.import_survey(core)
        core.select(self.project, ['moment-01'], 'One please')
        for settings in [{'fps': 0}, {'width': -1}, {'threads': True}, {'timeout': float('nan')}, {'height': '1920'}, {'preset': 'crop'}, {'font': str(self.root / 'missing.ttf')}, {'unknown': 1}]:
            with self.subTest(settings=settings), patch.object(core, '_rendering', side_effect=AssertionError('invalid options must fail first')):
                with self.assertRaises(ValueError):
                    core.generate(self.project, **settings)
            self.assertFalse((self.project / 'renders').exists())


if __name__ == '__main__':
    unittest.main()
