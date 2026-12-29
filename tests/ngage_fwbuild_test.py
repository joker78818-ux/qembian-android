"""Host pins for eka1/tools/ngage_fwbuild.py (the Windows Qt firmware builder).

The registry must cover exactly ngage_run.MODELS (every bootable model's firmware layout
must land where MODELS expects it), the per-family step plans must select the right input
files and refuse the wrong ones readably, and the step runner must execute mkdir/copy/
check-rom/subprocess steps correctly on synthetic inputs. The Qt window itself is only
smoke-imported when PyQt6 exists (the module must import without it — lazy Qt).
Run: python3 -m unittest tests.ngage_fwbuild_test
"""
import json
import os
import struct
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')   # before any PyQt6 import (CI smoke)

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'eka1/tools'))
import ngage_fwbuild as fw  # noqa: E402
import ngage_run as nr  # noqa: E402


def rom_bytes(base=0x50000000):
    data = bytearray(0x1000)
    struct.pack_into('<I', data, 0x8C, base)
    return bytes(data)


class Registry(unittest.TestCase):
    def test_covers_every_model(self):
        self.assertEqual(set(fw.SPECS), set(nr.MODELS))

    def test_codename_roots(self):
        cases = {'nokian70': 'eka1/rm84', 'ngageqd': 'eka1/rh29', 'nokia6630': 'eka1/rm1',
                 'nokia9210': 'eka1/rae3', 'nokia9500': 'eka1/ra2', 'p910i': 'eka1/p910i',
                 'nokia7710': 'eka1/rm12'}
        for model, want in cases.items():
            # as_posix: on Windows str(Path) uses backslashes, the want strings don't
            self.assertEqual(want, fw.codename_root(model).relative_to(fw.ROOT).as_posix(), model)
        # and the derived root really is the prefix of the rom/ppm paths MODELS expects
        for model, m in nr.MODELS.items():
            root = fw.codename_root(model)
            self.assertTrue(str(m['rom']).startswith(str(root)), model)


class Dct4Plan(unittest.TestCase):
    def test_steps(self):
        files = [Path('fw/RH2941.0C1'), Path('fw/RH2941.026')]
        out = Path('eka1/rh29')
        steps, warns = fw.plan_build('ngageqd', files, out)
        self.assertEqual([], warns)
        self.assertEqual('run', steps[0][0])
        self.assertTrue(str(steps[0][1][0]).endswith('eka1_extract.py'))
        self.assertEqual(['-o', str(out / 'output')], [str(x) for x in steps[0][1][-2:]])
        self.assertTrue(str(steps[1][1][0]).endswith('dct4_extract.py'))
        self.assertEqual(str(out / 'extracted'), str(steps[1][1][-1]))
        self.assertEqual(('check-rom', out / 'output' / 'rom' / 'ROM.bin'), steps[2])

    def test_missing_ppm_is_readable(self):
        with self.assertRaises(fw.BuildError) as cm:
            fw.plan_build('ngageqd', [Path('fw/RH2941.0C1')], Path('eka1/rh29'))
        self.assertIn('RH2941.026', str(cm.exception))

    def test_no_files(self):
        with self.assertRaises(fw.BuildError):
            fw.plan_build('nokia6600', [], Path('eka1/nhl10'))


class FiascoPlan(unittest.TestCase):
    def test_n70_steps_and_user_start(self):
        files = [Path('fw/RM84_51003301.C0'), Path('fw/RM84_51003301.V05')]
        out = Path('eka1/rm84')
        steps, _ = fw.plan_build('nokian70', files, out)
        kinds = [s[0] for s in steps]
        self.assertEqual(['run', 'run', 'fiasco-inflate', 'rm1-nand', 'check-rom'], kinds)
        inflate = steps[2]
        self.assertEqual(out / 'fiasco' / 'core', inflate[1])
        self.assertEqual(out / 'core' / 'ROM.bin', inflate[2])
        self.assertEqual(out / 'output' / 'rom' / 'rofs.img', inflate[3])
        nand = steps[3]
        self.assertEqual(out / 'core' / 'nand.img', nand[1])
        self.assertEqual(out / 'fiasco' / 'v05', nand[3])
        self.assertEqual(0x2600000, nand[4])

    def test_6630_uses_rm1_nand_default_user_start(self):
        files = [Path('fw/RM1_6.050340_B4.C0R'), Path('fw/RM1_6.050340.v27')]
        steps, _ = fw.plan_build('nokia6630', files, Path('eka1/rm1'))
        self.assertIsNone(steps[3][4])

    def test_two_cores_refused(self):
        files = [Path('a/RM84_1.C0'), Path('b/RM84_2.C0'), Path('fw/RM84_1.V05')]
        with self.assertRaises(fw.BuildError) as cm:
            fw.plan_build('nokian70', files, Path('eka1/rm84'))
        self.assertIn('several core', str(cm.exception))

    def test_no_variant_refused(self):
        with self.assertRaises(fw.BuildError) as cm:
            fw.plan_build('nokian70', [Path('fw/RM84_51003301.C0')], Path('eka1/rm84'))
        self.assertIn('no variant', str(cm.exception))


class OtherPlans(unittest.TestCase):
    def test_rae3(self):
        steps, _ = fw.plan_build('nokia9210', [Path('fw/RAE33004.130')], Path('eka1/rae3'))
        self.assertEqual('mkdir', steps[0][0])
        self.assertTrue(str(steps[1][1][0]).endswith('rae3_extract.py'))
        self.assertNotIn('--rae5', [str(x) for x in steps[1][1]])
        with self.assertRaises(fw.BuildError):
            fw.plan_build('nokia9210', [Path('fw/RAE33004.000')], Path('eka1/rae3'))

    def test_rae5(self):
        steps, _ = fw.plan_build('nokia9210i', [Path('fw/RAE5600.000')], Path('eka1/rae5'))
        self.assertIn('--rae5', [str(x) for x in steps[1][1]])

    def test_ra2(self):
        files = [Path('fw/RA2n6270.c01'), Path('fw/RA2n6270.l18'), Path('fw/RA2n6270.u18')]
        steps, _ = fw.plan_build('nokia9500', files, Path('eka1/ra2'))
        self.assertEqual(['run', 'ra2-core', 'check-rom'], [s[0] for s in steps])

    def test_manual_uiq(self):
        steps, warns = fw.plan_build('p910i', [Path('fw/whatever.bin')], Path('eka1/p910i'))
        self.assertEqual([], steps)
        self.assertTrue(warns and 'semc' in warns[0])


class RunSteps(unittest.TestCase):
    def test_check_rom_and_copy(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rom = td / 'ROM.bin'
            rom.write_bytes(rom_bytes())
            log = []
            fw.run_steps([('check-rom', rom), ('copy', rom, td / 'x' / 'ROM2.bin')], log.append)
            self.assertTrue((td / 'x' / 'ROM2.bin').is_file())
            self.assertTrue(any('ROM OK' in s for s in log))

    def test_check_rom_rejects_wrong_base_and_missing(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            bad = td / 'ROM.bin'
            bad.write_bytes(rom_bytes(base=0x1234))
            with self.assertRaises(fw.BuildError):
                fw.run_steps([('check-rom', bad)], lambda s: None)
            with self.assertRaises(fw.BuildError):
                fw.run_steps([('check-rom', td / 'nope.bin')], lambda s: None)

    def test_run_step_streams_and_propagates_exit(self):
        with tempfile.TemporaryDirectory() as td:
            tool = Path(td) / 'tool.py'
            tool.write_text('import sys\nprint("hello from tool")\nsys.exit(int(sys.argv[1]))\n')
            log = []
            fw.run_steps([('run', [tool, '0'])], log.append)
            self.assertTrue(any('hello from tool' in s for s in log))
            with self.assertRaises(fw.BuildError):
                fw.run_steps([('run', [tool, '3'])], lambda s: None)

    def test_ra2_core_picks_c_image(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            images = td / 'images'
            d = images / 'RA2n6270.u18'
            d.mkdir(parents=True)
            (d / 'r01-C.img').write_bytes(rom_bytes())
            (d / 'r02-V.img').write_bytes(b'variant')
            (images / 'manifest.json').write_text(json.dumps([
                {'file': 'RA2n6270.u18', 'tag': '001C22010101.00(00)', 'image': 'r01-C.img'},
                {'file': 'RA2n6270.u18', 'tag': '001V22010101.00(00)', 'image': 'r02-V.img'},
            ]))
            fw.run_steps([('ra2-core', images, td / 'core' / 'ROM.bin'),
                          ('check-rom', td / 'core' / 'ROM.bin')], lambda s: None)
            self.assertEqual(rom_bytes(), (td / 'core' / 'ROM.bin').read_bytes())

    def test_manual_build_logs_note_only(self):
        log = []
        warns = fw.run_build('p800', [Path('x.bin')], Path('eka1/p800'), log.append)
        self.assertTrue(warns)
        self.assertTrue(any('semc' in s for s in log))


class Zip(unittest.TestCase):
    def test_unpack(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            z = td / 'RM84.zip'
            with zipfile.ZipFile(z, 'w') as zf:
                zf.writestr('RM84_51003301.C0', b'core')
                zf.writestr('sub/RM84_51003301.V05', b'variant')
                zf.writestr('__MACOSX/._RM84_51003301.C0', b'junk')
            got = fw.unpack_zip(z, td / 'out')
            names = [p.name for p in got]
            self.assertEqual(['RM84_51003301.C0', 'RM84_51003301.V05'], names)
            self.assertEqual(b'variant', (td / 'out' / 'sub' / 'RM84_51003301.V05').read_bytes())


@unittest.skipUnless(fw.HAVE_QT, 'PyQt6 not installed (CI installs it on windows-latest)')
class GuiSmoke(unittest.TestCase):
    """The real window, offscreen: constructs, switches models, and runs one build
    (with fake firmware, so it must fail cleanly through the worker thread)."""

    @classmethod
    def setUpClass(cls):
        cls.app = fw.QtWidgets.QApplication.instance() or fw.QtWidgets.QApplication([])

    def _window(self):
        w = fw.Window()
        self.addCleanup(w.close)
        return w

    def _select(self, w, model):
        i = w.model_box.findData(model)
        self.assertGreaterEqual(i, 0, model)
        w.model_box.setCurrentIndex(i)

    def test_window_defaults(self):
        w = self._window()
        self.assertEqual(24, w.model_box.count())
        self.assertEqual('nokian70', w._model())
        self.assertTrue(w.out_edit.text().replace('\\', '/').endswith('eka1/rm84'),
                        w.out_edit.text())
        self.assertTrue(w.build_btn.isEnabled())
        self.assertIn('BB5 FIASCO', w.hint.text())

    def test_manual_model_disables_build_then_switch_back(self):
        w = self._window()
        self._select(w, 'p910i')
        self.assertFalse(w.build_btn.isEnabled())
        self.assertIn('semc', w.hint.text())
        self._select(w, 'nokia6630')
        self.assertTrue(w.build_btn.isEnabled())
        self.assertTrue(w.out_edit.text().replace('\\', '/').endswith('eka1/rm1'),
                        w.out_edit.text())

    def test_build_with_fake_firmware_fails_cleanly(self):
        w = self._window()
        with tempfile.TemporaryDirectory() as td:
            for name in ('RM84_51003301.C0', 'RM84_51003301.V05'):
                (Path(td) / name).write_bytes(b'not a real fiasco file')
            w._add_paths([Path(td) / 'RM84_51003301.C0', Path(td) / 'RM84_51003301.V05'])
            self.assertEqual(2, w.file_list.count())
            w._build()
            self.assertIsNotNone(w.worker)
            for _ in range(2400):                     # ~2 min budget, pumped manually
                self.app.processEvents()
                if not w.worker.isRunning():
                    break
                time.sleep(0.05)
            self.assertFalse(w.worker.isRunning())
            w.worker.wait(5000)
            self.assertTrue(w.status.text().startswith('Failed'), w.status.text())
            self.assertTrue(w.build_btn.isEnabled())


class NoQtFallback(unittest.TestCase):
    @unittest.skipIf(fw.HAVE_QT, 'PyQt6 present on this host')
    def test_gui_main_returns_2_without_qt(self):
        self.assertEqual(2, fw.gui_main([]))


if __name__ == '__main__':
    unittest.main()
