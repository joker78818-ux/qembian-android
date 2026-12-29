"""Windows (MSYS2/MinGW64) build of the EKA1 QEMU and the tools' Windows paths.

The pins: the build script and the CI workflow exist and agree (same script, same exe name,
the NGAGE machines smoke-tested), the boards' flash I/O goes through the portable helpers
(qemu_open_old + O_BINARY, ngage_pread/pwrite in ngage_io.h), and the session tools carry
their Windows transport (TCP ctl via ctl.port, repo-relative QMP paths, the -win exe default).
Run: python3 -m unittest tests.windows_build_test
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def read(*parts):
    return (REPO.joinpath(*parts)).read_text(encoding='utf-8', errors='replace')


class WindowsBuild(unittest.TestCase):
    def test_build_script(self):
        s = read('scripts/build-qemu-ngage-win.sh')
        for want in ('build/qemu-ngage-win', 'qemu-system-arm.exe', 'sources.lock',
                     '--disable-slirp', 'patches/qemu-ngage/*.patch', 'CONFIG_NGAGE',
                     # MSYS2 tar cannot create the u-boot symlinks under roms/ on Windows
                     '--exclude "qemu-$VER/roms/*"',
                     # the ninja target is qemu-system-arm.exe on Windows (run 52574484985)
                     '-t targets',
                     # a no-match grep must not pipefail-kill the script before its echo
                     'head -40 || true'):
            self.assertIn(want, s)

    def test_build_script_syntax(self):
        # bash parses incrementally: a stray token near EOF (run 52580852826) only bites
        # AFTER a successful 15-minute build, so pin the whole file up front
        import shutil
        import subprocess
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('no bash on this host')
        r = subprocess.run([bash, '-n', str(REPO / 'scripts/build-qemu-ngage-win.sh')],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_workflow(self):
        w = read('.github/workflows/windows-qemu-ngage.yml')
        for want in ('windows-latest', 'setup-msys2', 'UCRT64', 'build-qemu-ngage-win.sh',
                     'qemu-system-arm.exe', '-machine help', 'qemu-system-arm-win64',
                     'mingw-w64-ucrt-x86_64-pixman'):
            self.assertIn(want, w)
        # the shell must be the format-string form: unquoted `{msystem: ...}` dies at YAML
        # parse (run 52565484997) and even quoted the runner rejects it as an invalid shell
        # option (run 52571232570) — the environment comes from setup-msys2's msystem: input
        self.assertIn('shell: "msys2 {0}"', w)
        self.assertNotIn('{msystem:', w)
        self.assertNotIn('mingw-w64-x86_64-pixman', w)
        # the MSYS tools the script shells out to (git: meson wrap downloads, run 52572963327),
        # and the build log must land in the job summary (the raw run log is not always
        # fetchable; run 52571743186 died exit 2)
        for want in ('GITHUB_STEP_SUMMARY', 'curl xz patch git diffutils'):
            self.assertIn(want, w)
        # *.sh stays LF on Windows checkouts (.gitattributes), or bash sees \r tokens
        self.assertIn('*.sh text eol=lf', read('.gitattributes'))

    def test_fwbuild_workflow(self):
        w = read('.github/workflows/windows-fwbuild.yml')
        for want in ('windows-latest', 'setup-python', 'PyQt6',
                     'tests.ngage_fwbuild_test', 'tests.qembian_app_test',
                     'QT_QPA_PLATFORM=offscreen',
                     'ngage_fwbuild.py --list', 'qembian.py --check'):
            self.assertIn(want, w)

    def test_exe_workflow(self):
        w = read('.github/workflows/windows-exe.yml')
        for want in ('windows-latest', 'pyinstaller', 'packaging/qembian.spec',
                     'Qembian-win64', '--check', 'rm1_nand.py'):
            self.assertIn(want, w)
        spec = read('packaging/qembian.spec')
        for want in ('qembian.py', 'ngage_phone', 'console=False'):
            self.assertIn(want, spec)

    def test_portable_flash_io(self):
        h = read('src/qemu-ngage/hw/arm/ngage_io.h')
        self.assertIn('ngage_pread', h)
        self.assertIn('ngage_pwrite', h)
        soc = read('src/qemu-ngage/hw/arm/nokia6630_soc.c')
        self.assertIn('qemu_open_old(flash, O_RDWR | O_CREAT | O_BINARY, 0644)', soc)
        self.assertIn('ngage_pwrite(', soc)
        self.assertNotIn(' pwrite(rm1_nand_fd', soc)   # no raw pwrite( left (ngage_ prefix aside)

    def test_tools_windows_paths(self):
        run = read('eka1/tools/ngage_run.py')
        self.assertIn('qemu-system-arm.exe', run)
        self.assertIn('def sock_path', run)
        sess = read('eka1/tools/ngage_sess.py')
        self.assertIn('ctl.port', sess)
        self.assertIn("os.name == 'posix'", sess)
        self.assertIn('nr.sock_path', sess)

    def test_doc(self):
        d = read('docs/windows.md')
        for want in ('MSYS2', 'build-qemu-ngage-win.sh', 'ngage_phone.py', 'PyQt6',
                     'ngage_fwbuild.py', 'qembian.py'):
            self.assertIn(want, d)


if __name__ == '__main__':
    unittest.main()
