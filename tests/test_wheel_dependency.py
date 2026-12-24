"""Behavior checks for adding Requires-Dist entries to a built wheel."""
import base64
import csv
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.add_wheel_dependency import add_requirement


class AddWheelDependencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wheel = Path(self.tmp.name) / 'ascend_catlass-2.3.2.dev1-cp312-cp312-linux_x86_64.whl'
        dist_info = 'ascend_catlass-2.3.2.dev1.dist-info'
        metadata = b'Metadata-Version: 2.1\nName: ascend-catlass\nVersion: 2.3.2.dev1\nRequires-Dist: numpy>=1.24\n\nLong description\n'
        record_rows = [
            ['ascend_catlass/__init__.py', 'sha256=abc', '1'],
            [dist_info + '/METADATA', '', '0'],
            [dist_info + '/RECORD', '', ''],
        ]
        output = io.StringIO()
        csv.writer(output, lineterminator='\n').writerows(record_rows)
        with zipfile.ZipFile(self.wheel, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('ascend_catlass/__init__.py', '')
            archive.writestr(dist_info + '/METADATA', metadata)
            archive.writestr(dist_info + '/RECORD', output.getvalue())

    def test_requirement_is_added_and_record_is_refreshed(self):
        add_requirement(self.wheel, ['cann-shmem==1.9.0.post20261214'])
        with zipfile.ZipFile(self.wheel) as archive:
            names = archive.namelist()
            dist_info = next(name for name in names if name.endswith('.dist-info/METADATA')).rsplit('/', 1)[0]
            metadata = archive.read(dist_info + '/METADATA').decode()
            rows = list(csv.reader(io.StringIO(archive.read(dist_info + '/RECORD').decode())))
        headers, _, body = metadata.partition('\n\n')
        self.assertIn('Requires-Dist: cann-shmem==1.9.0.post20261214', headers.splitlines())
        self.assertIn('Requires-Dist: numpy>=1.24', headers.splitlines())
        self.assertEqual(body, 'Long description\n')
        row = next(row for row in rows if row[0] == dist_info + '/METADATA')
        expected = base64.urlsafe_b64encode(hashlib.sha256(metadata.encode()).digest()).rstrip(b'=').decode()
        self.assertEqual(row[1], 'sha256=' + expected)
        self.assertEqual(row[2], str(len(metadata.encode())))
        self.assertEqual(rows[0], ['ascend_catlass/__init__.py', 'sha256=abc', '1'])
        self.assertEqual(rows[-1], [dist_info + '/RECORD', '', ''])

    def test_duplicate_requirement_is_not_added_twice(self):
        add_requirement(self.wheel, ['cann-shmem==1.9.0.post20261214'])
        add_requirement(self.wheel, ['cann-shmem==1.9.0.post20261214'])
        with zipfile.ZipFile(self.wheel) as archive:
            metadata = next(archive.read(name) for name in archive.namelist() if name.endswith('.dist-info/METADATA'))
        self.assertEqual(metadata.decode().count('Requires-Dist: cann-shmem==1.9.0.post20261214'), 1)


if __name__ == '__main__':
    unittest.main()
