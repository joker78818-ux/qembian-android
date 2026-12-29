"""Host pins for eka1/tools/qembian.py (the whole-GUI Windows app).

Pure parts (tested everywhere): QEMU resolution order ($NGAGE_QEMU > bin\\ > dev build),
phone/session naming, the ngage_sess argv boot/stop are built with, and --check.
Window parts (only with PyQt6, e.g. the windows-latest CI): the real QembianWindow
constructs with both tabs, the QEMU status line is honest, and Boot with no QEMU
anywhere refuses readably instead of crashing.
Run: python3 -m unittest tests.qembian_app_test
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')   # before any PyQt6 import (CI smoke)

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'eka1/tools'))
import qembian as qb  # noqa: E402
import ngage_run as nr  # noqa: E402


class FindQemu(unittest.TestCase):
    def test_env_wins_even_when_missing(self):
        want = Path('everywhere/qemu.exe')
        got, src = qb.find_qemu(env={'NGAGE_QEMU': str(want)}, bin_dir=Path('nowhere'))
        self.assertEqual(want, got)
        self.assertEqual('NGAGE_QEMU', src)

    def test_bin_dir_second(self):
        with tempfile.TemporaryDirectory() as td:
            bindir = Path(td)
            exe = bindir / qb.QEMU_EXE
            exe.write_bytes(b'MZ')
            got, src = qb.find_qemu(env={}, bin_dir=bindir)
            self.assertEqual(exe, got)
            self.assertEqual('bin', src)

    def test_dev_build_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            dev = Path(td) / qb.QEMU_EXE
            dev.write_bytes(b'MZ')
            with mock.patch.object(qb.nr, 'QEMU', str(dev)):
                got, src = qb.find_qemu(env={}, bin_dir=Path(td) / 'empty-bin')
            self.assertEqual(dev, got)
            self.assertEqual('dev build', src)

    def test_none_found(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(qb.nr, 'QEMU', str(Path(td) / 'absent.exe')):
                got, src = qb.find_qemu(env={}, bin_dir=Path(td) / 'empty')
            self.assertIsNone(got)
            self.assertEqual('', src)

    def test_bin_dir_is_root_bin(self):
        self.assertEqual(qb.ROOT / 'bin', qb.BIN_DIR)
        self.assertEqual(qb.ROOT, nr.ROOT)


class Naming(unittest.TestCase):
    def test_session_and_flash_names(self):
        # identical to ngage_phone.main's: session 'phone-<name>', build/ngage/phones/<name>.flash
        self.assertEqual('phone-nokian70', qb.phone_session_name('nokian70'))
        self.assertEqual(qb.ROOT / 'build/ngage/phones/nokian70.flash',
                         qb.flash_path('nokian70'))

    def test_effective_phone_defaults_to_model(self):
        self.assertEqual('nokian70', qb.effective_phone('nokian70', ''))
        self.assertEqual('nokian70', qb.effective_phone('nokian70', '   '))
        self.assertEqual('work', qb.effective_phone('nokian70', ' work '))


class SessArgv(unittest.TestCase):
    def test_start_shape(self):
        argv = qb.sess_start_argv('nokian70', 'nokian70')
        self.assertEqual(qb.SESS_PY.name, Path(argv[1]).name)
        self.assertEqual(['-s', 'phone-nokian70', 'start', '--model', 'nokian70',
                          '--flash', str(qb.flash_path('nokian70'))], argv[2:])

    def test_start_with_mmc(self):
        argv = qb.sess_start_argv('nokia6630', 'mine', mmc='card.img')
        self.assertEqual(['--mmc', os.path.abspath('card.img')], argv[-2:])

    def test_stop_shape(self):
        argv = qb.sess_stop_argv('mine')
        self.assertEqual(['-s', 'phone-mine', 'stop'], argv[2:])


class CheckMode(unittest.TestCase):
    def test_check_found_via_env(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / qb.QEMU_EXE
            exe.write_bytes(b'MZ')
            out = io.StringIO()
            with mock.patch.dict(os.environ, {'NGAGE_QEMU': str(exe)}), \
                    contextlib.redirect_stdout(out):
                rc = qb.main(['--check'])
            self.assertEqual(0, rc)
            self.assertIn(str(exe), out.getvalue())

    def test_check_missing_everywhere(self):
        with tempfile.TemporaryDirectory() as td:
            out = io.StringIO()
            with mock.patch.dict(os.environ, {}, clear=True), \
                    mock.patch.object(qb, 'BIN_DIR', Path(td) / 'bin'), \
                    mock.patch.object(qb.nr, 'QEMU', str(Path(td) / 'absent.exe')), \
                    contextlib.redirect_stdout(out):
                rc = qb.main(['--check'])
            self.assertEqual(1, rc)
            self.assertIn('bin', out.getvalue())


class FrozenEntry(unittest.TestCase):
    """The PyInstaller re-dispatch: [exe, -I?, tool.py, args...] must run the bundled
    tool with the tool's own argv and propagate its exit code."""

    def _tool(self, td, body):
        tool = Path(td) / 'rm1_nand.py'
        tool.write_text(body)
        return tool

    def test_runs_tool_and_propagates_code(self):
        with tempfile.TemporaryDirectory() as td:
            tool = self._tool(td, 'import sys\nprint("tool argv:", sys.argv[1:])\n'
                                  'sys.exit(int(sys.argv[1]))\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = qb._frozen_entry(['Qembian.exe', '-I', str(tool), '3'])
            self.assertEqual(3, rc)
            self.assertIn("tool argv: ['3']", out.getvalue())

    def test_no_dash_i(self):
        with tempfile.TemporaryDirectory() as td:
            tool = self._tool(td, 'import sys\nsys.exit(0)\n')
            self.assertEqual(0, qb._frozen_entry(['Qembian.exe', str(tool)]))

    def test_not_a_tool_invocation(self):
        self.assertIsNone(qb._frozen_entry(['Qembian.exe']))
        self.assertIsNone(qb._frozen_entry(['Qembian.exe', '--check']))
        self.assertIsNone(qb._frozen_entry(['Qembian.exe', '-I', '--check']))
        self.assertIsNone(qb._frozen_entry(['Qembian.exe', 'notes.txt']))   # unknown name
        self.assertIsNone(qb._frozen_entry(['Qembian.exe', 'rm1_nand.py']))  # missing file

    def test_bin_dir_beside_exe_when_frozen(self):
        with mock.patch.object(sys, 'frozen', True, create=True), \
                mock.patch.object(sys, 'executable', r'C:\apps\Qembian\Qembian.exe'):
            got = qb.default_bin_dir()
        self.assertEqual(Path(r'C:\apps\Qembian\Qembian.exe').resolve().parent / 'bin', got)

    def test_bin_dir_in_repo_when_not_frozen(self):
        with mock.patch.object(sys, 'frozen', False, create=True):
            self.assertEqual(qb.ROOT / 'bin', qb.default_bin_dir())


@unittest.skipUnless(qb.HAVE_QT, 'PyQt6 not installed (CI installs it on windows-latest)')
class GuiSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qb.QtWidgets.QApplication.instance() or qb.QtWidgets.QApplication([])

    def _window(self):
        w = qb.QembianWindow()
        self.addCleanup(w.close)
        return w

    def test_window_tabs_and_qemu_status(self):
        w = self._window()
        self.assertEqual(2, w.tabs.count())
        self.assertEqual('Firmware', w.tabs.tabText(0))
        self.assertEqual('Phone', w.tabs.tabText(1))
        self.assertIn('QEMU', w.qemu_label.text())
        self.assertIsNotNone(w._fw_shell)   # firmware tab's shell kept alive
        self.assertEqual(24, w.phone_tab.model_box.count())

    def test_boot_without_qemu_refuses_readably(self):
        w = self._window()
        with mock.patch.object(qb, 'find_qemu', return_value=(None, '')):
            w.phone_tab._boot()
        self.assertIsNone(w.phone_tab.phone_widget)
        self.assertIn('QEMU not found', w.phone_tab.status_label.text())


class NoQtFallback(unittest.TestCase):
    @unittest.skipIf(qb.HAVE_QT, 'PyQt6 present on this host')
    def test_gui_main_returns_2_without_qt(self):
        self.assertEqual(2, qb.gui_main([]))


if __name__ == '__main__':
    unittest.main()
