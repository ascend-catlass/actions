"""Behavior checks for joint wheel injection and release normalization."""
import base64
import csv
from email.parser import Parser
import hashlib
import io
import json
from pathlib import Path
import tempfile
import shutil
import unittest
import zipfile

from wheel.wheelfile import WheelFile
from scripts.joint_wheel_pack import matching_release, merge_wheel, normalize_version
from scripts.joint_wheel import verify_wheel
from tests.test_joint_wheel import PAYLOAD


class PackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / 'source/catccos'
        (self.source / 'tla_dist').mkdir(parents=True)
        (self.source / '__init__.py').write_text('')
        (self.source / 'tla_dist/__init__.py').write_text('')
        self.native = self.root / 'build/python/catccos/tla_dist'
        (self.native / 'bin').mkdir(parents=True)
        (self.native / 'bin/TlaDistCompile').write_bytes(b'executable')
        (self.native / '_pipeline.cpython-312-x86_64-linux-gnu.so').write_bytes(b'native')
        (self.native / 'bc_src').mkdir()
        self.external = self.root / 'external'
        for name in ('Vector/remote.cpp', 'include/catccos/header.hpp', 'include/catccos/catccos.hpp', *(f'Vector/{module}.cpp' for module in ('amo', 'collective', 'direct', 'mem', 'rma'))):
            path = self.external / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'real source')
        for name in ('Vector', 'include'):
            shutil.copytree(self.external / name, self.native / 'bc_src' / name)
        (self.native / 'bc_src/RemoteCopyTypes.inc').write_text('generated types')
        self.info = dict(package_version='2.3.1b1', catlass_sha='1'*40, catccos_sha='2'*40,
                         shmem_sha='3'*40, npuir_sha='4'*40, cann_version='not-used', python_version='3.12.9')
        self.wheel = self.root / 'ascend_catlass-2.3.1b1-cp312-cp312-linux_x86_64.whl'
        self.dist_info = 'ascend_catlass-2.3.1b1.dist-info'
        with WheelFile(self.wheel, 'w') as archive:
            for name, content in PAYLOAD.items():
                if name.startswith('catlass/'):
                    if name == 'catlass/_version.py':
                        content = "__version__ = version = '2.3.1b1'\n"
                    archive.writestr(name, content.replace('1.2.3', '2.3.1b1'))
            archive.writestr(self.dist_info+'/WHEEL', 'Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: cp312-cp312-linux_x86_64\n')
            archive.writestr(self.dist_info+'/METADATA', 'Metadata-Version: 2.1\nName: ascend-catlass\nVersion: 2.3.1b1\nRequires-Dist: numpy>=1.24\n\nLong description\n')
            archive.writestr(self.dist_info+'/top_level.txt', 'catlass\n')

    def pack(self):
        return merge_wheel(self.wheel, self.source, self.root/'build', self.root/'out', self.info)

    def test_injection_dereferences_sources_and_preserves_metadata_headers(self):
        result = self.pack()
        # Remove link targets before reading: the wheel must contain standalone files.
        import shutil
        shutil.rmtree(self.external)
        with zipfile.ZipFile(result) as archive:
            names = archive.namelist()
            for path in ('Vector/remote.cpp', 'include/catccos/header.hpp'):
                name = 'catccos/tla_dist/bc_src/'+path
                self.assertEqual(archive.read(name), b'real source')
                self.assertNotEqual((archive.getinfo(name).external_attr >> 16) & 0o170000, 0o120000)
            metadata = Parser().parsestr(archive.read(self.dist_info+'/METADATA').decode())
            self.assertIn('cann-shmem==1.9.0.post20261214', metadata.get_all('Requires-Dist'))
            self.assertIn('numpy>=1.24', metadata.get_all('Requires-Dist'))
            self.assertEqual(metadata.get_payload(), 'Long description\n')
            self.assertEqual(archive.read(self.dist_info+'/top_level.txt').decode().split(), ['catccos', 'catlass'])
            info = json.loads(archive.read('catccos/CATCCOS_BUILD_INFO.json'))
            for key, value in self.info.items():
                self.assertEqual(info[key], value)
            self.assertTrue(info['build_time'])
            self.assertEqual(info['shmem_version'], '1.9.0.post20261214')
            record = csv.reader(io.StringIO(archive.read(self.dist_info+'/RECORD').decode()))
            for name, digest, size in record:
                if not digest:
                    continue
                content = archive.read(name)
                actual = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b'=').decode()
                self.assertEqual(digest, 'sha256='+actual)
                self.assertEqual(int(size), len(content))
            self.assertIn('catccos/tla_dist/bin/TlaDistCompile', names)
        self.assertTrue(result.with_suffix('.metadata.json').is_file())
        verify_wheel(result, '2.3.1b1', 'x86_64', source_bitcode=True)

    def test_directory_symlinks_are_dereferenced(self):
        for name in ('Vector', 'include'):
            destination = self.native / 'bc_src' / name
            shutil.rmtree(destination)
            try:
                destination.symlink_to(self.external / name, target_is_directory=True)
            except OSError:
                self.skipTest('Directory symlinks require Windows Developer Mode or elevated rights')
        self.test_injection_dereferences_sources_and_preserves_metadata_headers()

    def test_shmem_source_link_is_not_injected(self):
        shmem = self.root / 'shmem-source'
        (shmem / 'include').mkdir(parents=True)
        (shmem / 'include/shmem.h').write_text('header')
        try:
            (self.native / 'bc_src' / 'shmem').symlink_to(shmem, target_is_directory=True)
        except OSError:
            self.skipTest('Directory symlinks require Windows Developer Mode or elevated rights')
        result = self.pack()
        with zipfile.ZipFile(result) as archive:
            names = archive.namelist()
        self.assertFalse([n for n in names if n.startswith('catccos/tla_dist/bc_src/shmem')])
        self.assertIn('catccos/tla_dist/bc_src/include/catccos/header.hpp', names)

    def test_repaired_manylinux_tags_survive_repacking(self):
        platform_tag = 'manylinux_2_27_x86_64.manylinux_2_28_x86_64'
        path = self.root / f'ascend_catlass-2.3.1b1-cp312-cp312-{platform_tag}.whl'
        with zipfile.ZipFile(self.wheel) as source, WheelFile(path, 'w') as target:
            for name in source.namelist():
                if name.endswith('/RECORD'):
                    continue
                content = source.read(name)
                if name.endswith('/WHEEL'):
                    content = content.replace(b'linux_x86_64', platform_tag.encode())
                target.writestr(name, content)
        self.wheel = path
        result = self.pack()
        self.assertEqual(result.name, path.name)
        verify_wheel(result, '2.3.1b1', 'x86_64', source_bitcode=True)

    def test_missing_native_payload_fails(self):
        (self.native / 'bin/TlaDistCompile').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing CATCCOS'):
            self.pack()

    def test_wrong_version_fails(self):
        self.info['package_version'] = '2.3.2'
        with self.assertRaisesRegex(ValueError, 'Expected wheel version'):
            self.pack()

    def test_missing_source_tree_fails_verify(self):
        result = self.pack()
        broken = self.root / result.name
        with zipfile.ZipFile(result) as source, zipfile.ZipFile(broken, 'w') as target:
            for name in source.namelist():
                if '/bc_src/Vector/' not in name:
                    target.writestr(name, source.read(name))
        with self.assertRaisesRegex(ValueError, 'required source tree'):
            verify_wheel(broken, source_bitcode=True)


class ReleaseTests(unittest.TestCase):
    def test_prerelease_and_tag_spelling_are_equivalent(self):
        self.assertEqual(normalize_version('v2.3.1.b1'), '2.3.1b1')
        self.assertEqual(matching_release('2.3.1b1', ['v2.3.1.b1']), ('2.3.1b1', ['v2.3.1.b1']))
        self.assertEqual(matching_release('v2.3.1.b1', ['v2.3.1b1'])[0], '2.3.1b1')

    def test_missing_tag_reports_expected_and_actual(self):
        with self.assertRaisesRegex(ValueError, 'Expected CATLASS tag v2.3.1b1.*actual tags: v2.3.0'):
            matching_release('2.3.1b1', ['v2.3.0'])


if __name__ == '__main__':
    unittest.main()
