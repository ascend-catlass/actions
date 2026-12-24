"""Check the production PR and wheel workflow baseline contracts."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]

def workflow(name):
    return yaml.safe_load((ROOT / '.github/workflows' / name).read_text(encoding='utf-8'))

class BaselineTests(unittest.TestCase):
    def test_wheel_images_use_quay_mirror_with_fixed_upstream_digests(self):
        steps = workflow('build-dsl-wheel.yml')['jobs']['build']['steps']
        build = next(s for s in steps if s.get('name') == 'Build wheels')
        for arch, digest in {
            'X86_64': '53390351aeb4688114b02c36a23b3e6ce1166ee9b7afc5df1a4f776354fc764c',
            'AARCH64': 'ad74e53b713f3b07d8c889c526dc0c6500da9827b45e38739570875fef52e28f',
        }.items():
            self.assertEqual(build['env']['CIBW_MANYLINUX_' + arch + '_IMAGE'],
                             'quay.m.daocloud.io/pypa/manylinux_2_28_' + arch.lower() + '@sha256:' + digest)
        self.assertIn('cibuildwheel==4.2.1', build['run'])

    def test_each_wheel_job_prepares_its_host_python_before_building(self):
        steps = workflow('build-dsl-wheel.yml')['jobs']['build']['steps']
        setup = next(s for s in steps if s.get('uses', '').startswith('astral-sh/setup-uv@'))
        build = next(s for s in steps if s.get('name') == 'Build wheels')
        self.assertLess(steps.index(setup), steps.index(build))
        self.assertNotIn('if', setup)  # Required on both architectures, including replacement hosts.
        self.assertEqual(setup['with']['python-version'], '3.12')
        self.assertTrue(setup['with']['activate-environment'])
        self.assertTrue(setup['with']['no-project'])
        self.assertIn('${{ runner.temp }}', setup['with']['venv-path'])

    def test_hardware_jobs_download_tools_from_the_current_run(self):
        for filename, jobname in [('test-atomgit-pr.yml', 'merge-and-test'), ('validate-dsl-environment.yml', 'validate')]:
            config = workflow(filename)
            self.assertEqual(config['jobs']['tools']['uses'], './.github/workflows/package-hardware-tools.yml')
            job = config['jobs'][jobname]
            self.assertIn('tools', job['needs'])
            download = next(s for s in job['steps'] if s.get('uses') == 'actions/download-artifact@v4')
            self.assertEqual(download['with']['name'], 'catlass-hardware-tools')
            self.assertEqual(download['with']['path'], 'hardware-tools')
            self.assertFalse(any(s.get('uses') == 'actions/checkout@v4' for s in job['steps']))
        package = workflow('package-hardware-tools.yml')['jobs']['package']
        upload = next(s for s in package['steps'] if s.get('uses') == 'actions/upload-artifact@v4')
        self.assertTrue(upload['with']['include-hidden-files'])
        self.assertIn('.github', upload['with']['path'].splitlines())
        self.assertNotIn('.git', upload['with']['path'].splitlines())

    def test_pr_entrypoint_uses_expected_stages_and_image(self):
        main = workflow('test-atomgit-pr.yml')
        steps = main['jobs']['merge-and-test']['steps']
        container = next(s for s in steps if s.get('id') == 'create_container')
        self.assertEqual(container['with']['image-repository'], 'catlass-dsl-lab')
        self.assertEqual(container['with']['image-tag'], 'ubuntu24-py312-rdv-v2')
        self.assertEqual(container['with']['cann-root'], '/opt/cann_weekly/latest/ascend-toolkit')
        self.assertEqual(container['with']['npuir-root'], '/opt/AscendNPU-IR/latest/AscendNPU-IR')
        self.assertEqual([s['with']['suite'] for s in steps if s.get('with', {}).get('suite', '').startswith('dsl')],
                         ['dsl-dev', 'dsl-ir', 'dsl-lit', 'dsl'])

    def test_wheel_chain_uses_matching_archive_contract(self):
        wheel = workflow('build-dsl-wheel.yml')
        npuir = workflow('build-ascendnpu-ir-20261013.yml')
        self.assertEqual(wheel['jobs']['npuir']['uses'], './.github/workflows/build-ascendnpu-ir-20261013.yml')
        for key in ['NPUIR_BASELINE_DATE', 'NPUIR_LEGACY_POSTFIX', 'NPUIR_BUILD_CONTRACT', 'NPUIR_BUILD_FINGERPRINT']:
            self.assertEqual(wheel['env'][key], npuir['env'][key])
        self.assertEqual(wheel['jobs']['npuir']['with']['ref'], '${{ needs.resolve.outputs.npuir_sha }}')
        for name in ['nightly-dsl-wheel.yml', 'release-dsl-wheel.yml']:
            self.assertTrue(any(j.get('uses') == './.github/workflows/build-dsl-wheel.yml'
                                for j in workflow(name)['jobs'].values()))

    def test_wheel_build_mounts_only_cann_headers_for_tla_dist(self):
        wheel = workflow('build-dsl-wheel.yml')
        self.assertNotIn('CANN_ROOT', wheel['env'])
        steps = wheel['jobs']['build']['steps']
        build = next(s for s in steps if s['name'] == 'Build wheels')
        env = build['env']
        # TLA Dist needs acl headers through the SHMEM device headers; only the
        # CANN include directory is mounted read-only, without the CANN runtime.
        self.assertIn('ASCEND_HOME_PATH=/opt/cann', env['CIBW_ENVIRONMENT'])
        self.assertIn(':/opt/cann/include:ro', env['CIBW_CONTAINER_ENGINE'])
        self.assertNotIn('lib64', env['CIBW_CONTAINER_ENGINE'])
        self.assertNotIn('set_env.sh', env['CIBW_BEFORE_ALL'])
        self.assertNotIn('Validate CANN', [s['name'] for s in steps])

    def test_wheel_and_dependency_jobs_use_same_dedicated_worker_pool(self):
        wheel = workflow('build-dsl-wheel.yml')['jobs']['build']
        npuir = workflow('build-ascendnpu-ir-20261013.yml')['jobs']['prepare']
        expected = ['self-hosted', 'Linux', 'ascend-catlass-dsl-build', '${{ matrix.runner_arch }}']
        self.assertEqual(wheel['runs-on'], expected)
        self.assertEqual(npuir['runs-on'], '${{ matrix.runs_on }}')
        selector = workflow('build-ascendnpu-ir-20261013.yml')['jobs']['runners']
        self.assertEqual(selector['steps'][-1]['env']['DEFAULT_RUNNER_LABEL'], 'ascend-catlass-dsl-build')
        self.assertEqual(wheel['strategy']['matrix'], '${{ fromJSON(needs.resolve.outputs.build_matrix) }}')
        from scripts.wheel_build_selection import build_selection
        import json
        default_matrix = json.loads(build_selection('["3.10","3.11","3.12","3.13"]', '')['build_matrix'])
        self.assertEqual({row['target_arch']: row['runner_arch'] for row in default_matrix['include']},
                         {'x86_64': 'X64', 'aarch64': 'ARM64'})
        # Release transport needs network access, while historical diagnosis keeps its workers.
        self.assertEqual(workflow('release-dsl-wheel.yml')['jobs']['publish-atomgit']['runs-on'],
                         ['self-hosted', 'Linux', 'ascend-catlass-dsl-build', 'X64'])
        self.assertEqual(workflow('build-ascendnpu-ir-20260720.yml')['jobs']['prepare']['runs-on'],
                         ['self-hosted', 'publish', '${{ matrix.runner_arch }}'])

if __name__ == '__main__':
    unittest.main()
