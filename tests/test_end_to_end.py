"""Acceptance tests use synthetic video only; selections are test fixtures.

No actual human choice is manufactured for a real clipping project. These tests
exercise the explicit select API as a simulated user reply in an isolated tempdir.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'scripts' / 'clip.py'


def checksum(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg and ffprobe required')
class EndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.TemporaryDirectory(prefix='clip-skill-acceptance-')
        cls.fixture = Path(cls.base.name) / 'source video.mp4'
        subprocess.run([
            'ffmpeg','-hide_banner','-loglevel','error','-n',
            '-f','lavfi','-i','testsrc2=size=320x180:rate=24:duration=8',
            '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=8',
            '-c:v','libx264','-preset','ultrafast','-threads','2',
            '-pix_fmt','yuv420p','-c:a','aac','-shortest',str(cls.fixture),
        ], check=True,capture_output=True,timeout=45)

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='clip-project-')
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / 'project unicode-é [safe]'
        self.call('init',str(self.fixture),'--project',str(self.project),
                  '--captions',str(ROOT/'examples'/'captions.vtt'),
                  '--title','Synthetic test source','--credit','Synthetic test fixture')

    def call(self,*args,ok=True):
        # Deliberately execute outside the repo to test cwd independence.
        result = subprocess.run([sys.executable,str(CLI),*args],cwd=self.temp.name,
                                text=True,capture_output=True,timeout=180)
        if ok:
            self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
            try:
                return json.loads(result.stdout)
            except json.JSONDecodeError:
                self.fail('Successful command did not emit JSON: '+result.stdout)
        self.assertNotEqual(result.returncode,0,'Unexpected success: '+result.stdout)
        try:
            return json.loads(result.stderr)
        except json.JSONDecodeError:
            self.fail('Error was not structured JSON: '+result.stderr)

    def survey(self,path=None):
        return self.call('survey','--project',str(self.project),'--candidates',
                         str(path or ROOT/'examples'/'candidates.json'))

    def select_first(self):
        return self.call('select','--project',str(self.project),'--ids','moment-01',
                         '--user-choice','TEST FIXTURE ONLY: select candidate 1')

    def test_survey_never_renders_and_generation_requires_choice(self):
        self.survey()
        self.assertTrue((self.project/'candidates.md').exists())
        self.assertEqual(list(self.project.rglob('video.mp4')),[])
        self.call('generate','--project',str(self.project),'--preset','original',ok=False)
        self.assertEqual(list(self.project.rglob('video.mp4')),[])

    def test_chosen_clip_only_and_repeated_generation_preserves_prior_output(self):
        self.survey(); self.select_first()
        self.call('generate','--project',str(self.project),'--preset','original','--fps','24')
        videos = list(self.project.glob('renders/*/video.mp4'))
        self.assertEqual(len(videos),1)
        old = videos[0]; original_hash = checksum(old)
        manifest = json.loads((old.parent/'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('moment-01',json.dumps(manifest))
        self.call('verify',str(old),'--expected-duration','3')
        self.call('generate','--project',str(self.project),'--preset','original','--fps','24')
        self.assertEqual(len(list(self.project.glob('renders/*/video.mp4'))),2)
        self.assertEqual(checksum(old),original_hash)
        self.call('status','--project',str(self.project))

    def test_new_survey_invalidates_previous_choice(self):
        self.survey(); self.select_first()
        new_data = json.loads((ROOT/'examples'/'candidates.json').read_text(encoding='utf-8'))
        new_data['candidates'][0]['hook']='UPDATED TEST HOOK'
        path=Path(self.temp.name)/'changed-survey.json'
        path.write_text(json.dumps(new_data),encoding='utf-8')
        self.survey(path)
        self.call('generate','--project',str(self.project),'--preset','original',ok=False)
        self.assertEqual(list(self.project.glob('renders/*/video.mp4')),[])

    def test_modified_candidate_file_does_not_reuse_selection(self):
        self.survey(); self.select_first()
        path=self.project/'candidates.json'
        data=json.loads(path.read_text(encoding='utf-8'))
        data['candidates'][0]['hook']='TAMPERED TEST HOOK'
        path.write_text(json.dumps(data),encoding='utf-8')
        self.call('generate','--project',str(self.project),'--preset','original',ok=False)
        self.assertEqual(list(self.project.glob('renders/*/video.mp4')),[])

    def test_changed_source_fingerprint_blocks_generation(self):
        local=Path(self.temp.name)/'source changed.mp4'
        shutil.copyfile(self.fixture,local)
        other=Path(self.temp.name)/'changed-source-project'
        self.call('init',str(local),'--project',str(other))
        self.call('survey','--project',str(other),'--candidates',str(ROOT/'examples'/'candidates.json'))
        self.call('select','--project',str(other),'--ids','moment-01',
                  '--user-choice','TEST FIXTURE ONLY: select candidate 1')
        stat=local.stat()
        os.utime(local,ns=(stat.st_atime_ns,stat.st_mtime_ns+2_000_000_000))
        self.call('generate','--project',str(other),'--preset','original',ok=False)
        self.assertEqual(list(other.glob('renders/*/video.mp4')),[])

    def test_multiple_choices_generate_exactly_selected_count(self):
        self.survey()
        self.call('select','--project',str(self.project),'--ids','moment-01','moment-02',
                  '--user-choice','TEST FIXTURE ONLY: select candidates 1 and 2')
        self.call('generate','--project',str(self.project),'--preset','original','--fps','24')
        self.assertEqual(len(list(self.project.glob('renders/*/video.mp4'))),2)


if __name__=='__main__':
    unittest.main()
