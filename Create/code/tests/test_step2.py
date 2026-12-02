import hashlib
import tempfile
from pathlib import Path
import shutil
import tomllib
import unittest

import openpyxl

from step1_diagnose import DEFAULT_RUN
from step2_assemble import assemble


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = self.root/'run'
        (self.run/'submitted').mkdir(parents=True)
        (self.run/'workspace').mkdir()
        for name in ['submitted/AYI_DCF.xlsx','workspace/build.py','summary.json']:
            shutil.copy2(DEFAULT_RUN/name,self.run/name)

    def test_preserves_failed_artifact_and_keeps_answers_out_of_image_data(self):
        output = assemble(self.run,self.root/'task')
        source = self.run/'submitted/AYI_DCF.xlsx'
        self.assertEqual(source.read_bytes(),(output/'environment/data/broken.xlsx').read_bytes())
        data = {p.name for p in (output/'environment/data').iterdir()}
        self.assertEqual(data,{'broken.xlsx','original_build.py','inputs.json'})
        self.assertTrue((output/'environment/vendor/rewardkit/LICENSE').is_file())
        self.assertIn('verifiers/run.py',(output/'tests/test.sh').read_text())
        self.assertTrue((output/'tests/verifiers/codex_backend.py').is_file())
        config = tomllib.loads((output/'task.toml').read_text())
        self.assertGreaterEqual(config['verifier']['timeout_sec'],900)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),
                         __import__('json').loads((output/'provenance.json').read_text())['source_workbook_sha256'])

    def test_refuses_overwrite(self):
        output = self.root/'task'
        output.mkdir()
        (output/'sentinel').write_text('keep')
        with self.assertRaisesRegex(ValueError,'already exists'):
            assemble(self.run,output)
        self.assertEqual((output/'sentinel').read_text(),'keep')

    def test_rejects_other_failure_modes_before_publication(self):
        source = self.run/'submitted/AYI_DCF.xlsx'
        wb = openpyxl.load_workbook(source)
        wb['DCF']['B6'] = '=Historical!D4'
        wb.save(source)
        output = self.root/'task'
        with self.assertRaisesRegex(ValueError,'does not match'):
            assemble(self.run,output)
        self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
