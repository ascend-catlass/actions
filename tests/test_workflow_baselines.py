"""Check the production PR and wheel workflow baseline contracts."""
from pathlib import Path
import json
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def workflow(name):
    return yaml.safe_load((ROOT / '.github/workflows' / name).read_text(encoding='utf-8'))


class BaselineTests(unittest.TestCase):
    def test_wheel_images_use_dated_local_image_from_check_workflow(self):
        wheel = workflow('build-dsl-wheel.yml')
        build_job = wheel['jobs']['build']
        self.assertEqual(build_job['needs'], ['resolve', 'check_image'])
        build = next(s for s in build_job['steps'] if s.get('name') == 'Build wheels')
        for arch in ('X86_64', 'AARCH64'):
            self.assertEqual(build['env']['CIBW_MANYLINUX_' + arch + '_IMAGE'],
                             '${{ needs.check_image.outputs.image }}')
        self.assertEqual(build['env']['CIBW_BUILD_FRONTEND'], 'build; args: --no-isolation')
        self.assertIn('cibuildwheel==4.2.1', build['run'])
        self.assertNotIn('quay.m.daocloud.io', (ROOT / '.github/workflows/build-dsl-wheel.yml').read_text(encoding='utf-8'))
        check_image = wheel['jobs']['check_image']
        self.assertEqual(check_image['uses'], './.github/workflows/check-dsl-wheel-image.yml')
        self.assertEqual(check_image['with']['image_date'], '${{ needs.resolve.outputs.image_date }}')
        self.assertEqual(check_image['with']['target_arch'], "${{ inputs.target_arch || '' }}")
        resolve = wheel['jobs']['resolve']
        self.assertEqual(resolve['outputs']['image_date'], '${{ steps.image.outputs.image_date }}')
        image_step = next(s for s in resolve['steps'] if s.get('id') == 'image')
        self.assertIn('scripts/wheel_build_image.py date', image_step['run'])

    def test_dated_image_check_workflow_validates_and_checks_worker_local_image(self):
        check = workflow('check-dsl-wheel-image.yml')
        triggers = check.get('on', check.get(True))['workflow_call']
        self.assertTrue(triggers['inputs']['image_date']['required'])
        self.assertEqual(triggers['inputs']['target_arch']['default'], '')
        self.assertEqual(triggers['outputs']['image']['value'], '${{ jobs.select.outputs.image }}')
        self.assertEqual(triggers['outputs']['image_date']['value'], '${{ jobs.select.outputs.image_date }}')
        select = check['jobs']['select']
        image_step = next(s for s in select['steps'] if s.get('id') == 'image')
        self.assertIn('scripts/wheel_build_image.py select', image_step['run'])
        check_job = check['jobs']['check']
        self.assertEqual(check_job['runs-on'],
                         ['self-hosted', 'Linux', 'ascend-catlass-dsl-build', '${{ matrix.runner_arch }}'])
        self.assertEqual(check_job['strategy']['matrix'],
                         '${{ fromJSON(needs.select.outputs.check_matrix) }}')
        text = (ROOT / '.github/workflows/check-dsl-wheel-image.yml').read_text(encoding='utf-8')
        self.assertIn('docker image inspect "${IMAGE}"', text)
        self.assertIn('x86_64:amd64', text)
        self.assertIn('aarch64:arm64', text)
        self.assertIn('/opt/AscendNPU-IR/build/install/lib/cmake/mlir/MLIRConfig.cmake', text)
        self.assertIn('19.*:19.*', text)
        self.assertIn('cp310 cp311 cp312 cp313', text)
        self.assertIn('catlass-python-wheelbuild:', text)
        self.assertIn('--pull=never', text)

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

    def test_wheel_chain_uses_checked_image_and_keeps_legacy_npuir_files(self):
        wheel = workflow('build-dsl-wheel.yml')
        self.assertNotIn('npuir', wheel['jobs'])
        self.assertNotIn('npuir-local-archive', (ROOT / '.github/workflows/build-dsl-wheel.yml').read_text(encoding='utf-8'))
        self.assertEqual(set(wheel['jobs']), {'resolve', 'check_image', 'build', 'notify'})
        for legacy in [
            '.github/workflows/build-ascendnpu-ir-20261013.yml',
            '.github/workflows/build-ascendnpu-ir-20260720.yml',
            '.github/actions/npuir-local-archive/action.yml',
        ]:
            self.assertTrue((ROOT / legacy).is_file(), legacy)
        # Historical NPUIR workflows remain callable and keep their archive contract.
        npuir = workflow('build-ascendnpu-ir-20261013.yml')
        for key in ['NPUIR_BASELINE_DATE', 'NPUIR_LEGACY_POSTFIX', 'NPUIR_BUILD_CONTRACT', 'NPUIR_BUILD_FINGERPRINT']:
            self.assertIn(key, npuir['env'])
        for name in ['nightly-dsl-wheel.yml', 'release-dsl-wheel.yml', 'pr-dsl-wheel.yml']:
            caller = workflow(name)
            builder = next(j for j in caller['jobs'].values()
                           if j.get('uses') == './.github/workflows/build-dsl-wheel.yml')
            self.assertEqual(builder['with']['image_date'], "${{ inputs.image_date || '' }}")
            triggers = caller.get('on', caller.get(True))
            self.assertFalse(triggers['workflow_dispatch']['inputs']['image_date']['required'])
            self.assertEqual(triggers['workflow_dispatch']['inputs']['image_date']['default'], '')

    def test_wheel_build_mounts_only_cann_headers_for_tla_dist(self):
        wheel = workflow('build-dsl-wheel.yml')
        self.assertNotIn('CANN_ROOT', wheel.get('env', {}))
        steps = wheel['jobs']['build']['steps']
        self.assertFalse(any(s.get('uses') == './.github/actions/npuir-local-archive' for s in steps))
        self.assertNotIn('Select worker-local NPUIR for CATLASS gitlink', [s['name'] for s in steps])
        build = next(s for s in steps if s['name'] == 'Build wheels')
        env = build['env']
        # TLA Dist needs acl headers through the SHMEM device headers; only the
        # CANN include directory is mounted read-only, without the CANN runtime.
        self.assertIn('ASCEND_HOME_PATH=/opt/cann', env['CIBW_ENVIRONMENT'])
        self.assertIn(':/opt/cann/include:ro', env['CIBW_CONTAINER_ENGINE'])
        self.assertNotIn('/opt/AscendNPU-IR:ro', env['CIBW_CONTAINER_ENGINE'])
        self.assertNotIn('steps.npuir', env['CIBW_CONTAINER_ENGINE'])
        self.assertNotIn('lib64', env['CIBW_CONTAINER_ENGINE'])
        self.assertNotIn('set_env.sh', env['CIBW_BEFORE_ALL'])
        before_all = env['CIBW_BEFORE_ALL']
        self.assertIn('test -f /opt/AscendNPU-IR/build/install/lib/cmake/mlir/MLIRConfig.cmake', before_all)
        self.assertIn('test -f /opt/cann/include/acl/acl_rt.h', before_all)
        for removed in ['dnf ', 'clang-19.1.7', '/etc/pip.conf', 'PIP_INDEX_URL', 'PIP_TRUSTED_HOST', 'repo.huaweicloud.com']:
            self.assertNotIn(removed, before_all)
            self.assertNotIn(removed, env['CIBW_ENVIRONMENT'])
        self.assertIn('SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASCEND_CATLASS=${{ needs.resolve.outputs.package_version }}',
                      env['CIBW_ENVIRONMENT'])
        self.assertIn('CATLASS_DSL_PREBUILT_ASCENDNPU_IR=/opt/AscendNPU-IR', env['CIBW_ENVIRONMENT'])
        self.assertIn('CC=/usr/bin/clang', env['CIBW_ENVIRONMENT'])
        self.assertIn('LDFLAGS=-fuse-ld=lld', env['CIBW_ENVIRONMENT'])
        self.assertNotIn('Validate CANN', [s['name'] for s in steps])
        checkout = next(s for s in steps if s['name'] == 'Check out workflow definitions with retry')
        self.assertIn('GITHUB_REF', checkout['run'])
        self.assertIn('refs/heads/*', checkout['run'])

    def test_wheel_metadata_records_image_and_keeps_npuir_filename(self):
        wheel = workflow('build-dsl-wheel.yml')
        steps = wheel['jobs']['build']['steps']
        collect = next(s for s in steps if s['name'] == 'Collect wheel metadata')
        self.assertEqual(collect['env']['NPUIR_SHA'], '${{ steps.source.outputs.npuir_sha }}')
        self.assertEqual(collect['env']['WHEELBUILD_IMAGE'], '${{ needs.check_image.outputs.image }}')
        self.assertEqual(collect['env']['WHEELBUILD_IMAGE_DATE'], '${{ needs.check_image.outputs.image_date }}')
        self.assertIn('npuir-metadata-${NPUIR_TARGET_ARCH}.md', collect['run'])
        self.assertIn('wheelbuild_image', collect['run'])
        self.assertIn('- Wheel build image:', collect['run'])
        upload = next(s for s in steps if s.get('uses') == 'actions/upload-artifact@v4')
        self.assertIn('npuir-metadata-${{ matrix.target_arch }}.md', upload['with']['path'])
        notify = wheel['jobs']['notify']
        self.assertIn('check_image', notify['needs'])
        self.assertNotIn('NPUIR_RESULT', notify['env'])
        self.assertEqual(notify['env']['CHECK_IMAGE_RESULT'], '${{ needs.check_image.result }}')

    def test_branch_test_runner_fallback_uses_retry_checkout(self):
        wheel = workflow('build-dsl-wheel.yml')
        check = workflow('check-dsl-wheel-image.yml')
        expected_runner = ['self-hosted', 'Linux', 'ascend-catlass-dsl-build', 'X64']
        branch_ref = 'refs/heads/codex/dsl-wheel-image-pipeline'
        on_branch = "${{ github.ref == '" + branch_ref + "' }}"
        off_branch = "${{ github.ref != '" + branch_ref + "' }}"
        for config, jobname in [(wheel, 'resolve'), (wheel, 'notify'), (check, 'select')]:
            job = config['jobs'][jobname]
            with self.subTest(job=jobname):
                self.assertEqual(job['runs-on'], expected_runner)
                steps = job['steps']
                retry = next(s for s in steps if s.get('name') == 'Check out workflow definitions with retry')
                self.assertEqual(retry['if'], on_branch)
                self.assertIn('GITHUB_REF', retry['run'])
                self.assertIn('refs/heads/*', retry['run'])
                accelerate = next(s for s in steps if s.get('name') == 'Accelerate GitHub clones on the slow self-hosted link')
                self.assertEqual(accelerate['if'], on_branch)
                self.assertIn('ghfast.top', accelerate['run'])
                if jobname in {'resolve', 'select'}:
                    legacy = next(s for s in steps if s.get('uses') == 'actions/checkout@v4')
                    self.assertEqual(legacy['if'], off_branch)
                    self.assertTrue(legacy['with']['persist-credentials'] is False)
        self.assertGreaterEqual(
            (ROOT / '.github/workflows/build-dsl-wheel.yml').read_text(encoding='utf-8')
            .count('# branch test only: restore ubuntu-latest before merge'), 2)
        self.assertIn(
            '# branch test only: restore ubuntu-latest before merge',
            (ROOT / '.github/workflows/check-dsl-wheel-image.yml').read_text(encoding='utf-8'))

    def test_wheel_and_dependency_jobs_use_same_dedicated_worker_pool(self):
        wheel = workflow('build-dsl-wheel.yml')['jobs']['build']
        check = workflow('check-dsl-wheel-image.yml')['jobs']['check']
        npuir = workflow('build-ascendnpu-ir-20261013.yml')['jobs']['prepare']
        expected = ['self-hosted', 'Linux', 'ascend-catlass-dsl-build', '${{ matrix.runner_arch }}']
        self.assertEqual(wheel['runs-on'], expected)
        self.assertEqual(check['runs-on'], expected)
        self.assertEqual(npuir['runs-on'], '${{ matrix.runs_on }}')
        selector = workflow('build-ascendnpu-ir-20261013.yml')['jobs']['runners']
        self.assertEqual(selector['steps'][-1]['env']['DEFAULT_RUNNER_LABEL'], 'ascend-catlass-dsl-build')
        self.assertEqual(wheel['strategy']['matrix'], '${{ fromJSON(needs.resolve.outputs.build_matrix) }}')
        from scripts.wheel_build_selection import build_selection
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
