#!/usr/bin/env python3
"""Nokia firmware builder for Windows (Qt): turn your phone's firmware files into the
layout the qembian tools boot from — the missing step 2 of docs/windows.md, automated.

  python eka1/tools/ngage_fwbuild.py            # the Qt window (Windows Python + PyQt6)
  python eka1/tools/ngage_fwbuild.py --list     # models, builders and their output dirs
  python eka1/tools/ngage_fwbuild.py --cli --model nokian70 RM84_51003301.C0 RM84_51003301.V05

Per model family it runs the same extractors the desktop bring-ups use, writing into the
model's own tree under eka1/ (the paths ngage_run.py MODELS expects):

  DCT4/Phoenix A2 (ngageqd, 6600, ...):  eka1_extract.py  -> <code>/output/rom/ROM.bin
                                         dct4_extract.py  -> <code>/extracted/<PPM file>/
  BB5 FIASCO (6630, 6680, N70, N72, N90): tools/fiasco.py split, xzip_core.py inflate
                                         -> <code>/core/ROM.bin + output/rom/rofs.img,
                                         rm1_nand.py      -> <code>/core/nand.img
  RAE-3 / RAE-5 (9210 / 9210i):          rae3_extract.py  -> <code>/core/ROM.bin
  RA-2 (9500, 9300, 9300i, 7710):        ra2_extract.py   -> <code>/images/ (+ the C image
                                         copied to <code>/core/ROM.bin)
  UIQ (P800/P900/P910i):                 not automated yet (tools/fw/semc.py flow — see
                                         docs/devices/se-p910i/bring-up.md); the app says so.

Firmware itself is never in this repo: you pick your own dump/package files (loose files,
a folder, or a .zip holding them). Originals are only read, never modified. The builder
registry (SPECS) and the step planning are pure Python and unit-tested headless
(tests/ngage_fwbuild_test.py); PyQt6 is imported lazily, only for the window.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import ngage_run as nr  # noqa: E402  (pure Python: MODELS + ROOT, no Qt)

ROOT = nr.ROOT
ROM_BASE = 0x50000000        # EKA1 core ROM base (TRomHeader at +0x8C), as in make_bundle.py

TOOLS = {
    'eka1_extract': ROOT / 'eka1/tools/eka1_extract.py',
    'dct4_extract': ROOT / 'eka1/dct4_extract.py',
    'fiasco': ROOT / 'tools/fiasco.py',
    'xzip_core': ROOT / 'eka1/tools/xzip_core.py',
    'rm1_nand': ROOT / 'eka1/tools/rm1_nand.py',
    'rae3_extract': ROOT / 'eka1/tools/rae3_extract.py',
    'ra2_extract': ROOT / 'eka1/tools/ra2_extract.py',
}

FAMILY_LABEL = {
    'dct4': 'DCT4 / Phoenix A2',
    'fiasco': 'BB5 FIASCO',
    'rae3': 'RAE-3',
    'rae5': 'RAE-5',
    'ra2': 'RA-2 records',
    'manual': 'UIQ — manual',
}

MANUAL_NOTE = ('UIQ phones (P800/P900/P910i) are not automated yet: their flow is '
               'tools/fw/semc.py extract (see docs/devices/se-p910i/bring-up.md). '
               'The expected end layout is eka1/<code>/core/ROM.bin (+ files.json).')


@dataclass(frozen=True)
class Spec:
    kind: str                       # dct4 | fiasco | rae3 | rae5 | ra2 | manual
    user_start: int | None = None   # fiasco only: SOS-USER (C:) offset for rm1_nand.py
    hint: str = ''                  # what to pick, shown in the window


SPECS = {
    # DCT4 / Phoenix A2: MCU file(s) + the PPM file (exact name in MODELS[model]['ppm'])
    'ngage': Spec('dct4', hint='the MCU (.3c1) and PPM (.326) files, e.g. nem440.3c1 + nem440.326'),
    'ngageqd': Spec('dct4', hint='the MCU (.0C1) and PPM (.026) files, e.g. RH2941.0C1 + RH2941.026'),
    'nokia3650': Spec('dct4', hint='the MCU and PPM files (e.g. NHL83...941.726)'),
    'nokia3660': Spec('dct4'),
    'nokia6600': Spec('dct4'),
    'nokia3230': Spec('dct4'),
    'nokia7610': Spec('dct4'),
    'nokia6670': Spec('dct4'),
    'nokia6260': Spec('dct4'),
    'nokia7650': Spec('dct4'),
    # BB5 FIASCO: fiasco.py split -> xzip_core.py inflate -> rm1_nand.py (make_bundle steps)
    'nokia6630': Spec('fiasco', hint='the core (.C0R) and variant (.v27) files, e.g. RM1_6.050340_B4.C0R + .v27'),
    'nokia6680': Spec('fiasco', hint='the core (.C0) and variant (.v27) files'),
    'nokian70': Spec('fiasco', user_start=0x2600000,
                     hint='the core (.C0) and variant (.V05) files, e.g. RM84_51003301.C0 + .V05'),
    'nokian72': Spec('fiasco', user_start=0x2600000, hint='the core (.C0) and variant (.V05) files'),
    'nokian90': Spec('fiasco', user_start=0x2600000, hint='the core (.C0) and variant (.V05) files'),
    # RAE-3 / RAE-5 Communicators: rae3_extract.py main file -> core/ROM.bin
    'nokia9210': Spec('rae3', hint='the main flash file (.130); the language .13x is not needed to boot'),
    'nokia9210i': Spec('rae5', hint='the main flash file (.000, firmware 6.00)'),
    # RA-2 Phoenix A2 record files: ra2_extract.py -> images/, C image -> core/ROM.bin
    'nokia9500': Spec('ra2', hint='the flash files (.c01/.l18/.u18), e.g. RA2n6270.c01 + .l18 + .u18'),
    'nokia9300': Spec('ra2'),
    'nokia9300i': Spec('ra2'),
    'nokia7710': Spec('ra2', hint='the flash files (.c1u/.V10), e.g. RM12mPR4.10.0.c1u + .V10'),
    # UIQ: semc.py flow, not automated (yet)
    'p800': Spec('manual'),
    'p900': Spec('manual'),
    'p910i': Spec('manual'),
}


class BuildError(Exception):
    """A readable refusal: wrong files for the model, or a failed stage."""


def codename_root(model: str) -> Path:
    """The model's own tree under eka1/ (derived from its ROM path in MODELS)."""
    rom = Path(nr.MODELS[model]['rom'])
    try:
        rel = rom.relative_to(ROOT)
    except ValueError:
        rel = rom
    parts = rel.parts
    if len(parts) >= 2 and parts[0] == 'eka1':
        return ROOT / parts[0] / parts[1]
    return ROOT / 'eka1' / model


# ---------------------------------------------------------------------------
# planning: pure functions model+files -> steps (tuples, see run_steps)
# ---------------------------------------------------------------------------

def _one(files, suffixes, what, model):
    found = [f for f in files if f.suffix.lower() in suffixes]
    if not found:
        raise BuildError('%s: no %s file (%s) among: %s'
                         % (model, what, '/'.join(sorted(suffixes)),
                            ', '.join(f.name for f in files) or '(nothing picked)'))
    if len(found) > 1:
        raise BuildError('%s: several %s files (%s); pick exactly one'
                         % (model, what, ', '.join(f.name for f in found)))
    return found[0]


def plan_build(model: str, files, out_root: Path):
    """(steps, warnings) for building `model` from `files` into `out_root` (its codename
    tree). Raises BuildError with a readable message when the files don't fit the model."""
    if model not in SPECS:
        raise BuildError('unknown model %r (known: %s)' % (model, ', '.join(sorted(SPECS))))
    if model not in nr.MODELS:
        raise BuildError('%s is not in ngage_run.MODELS — cannot derive its layout' % model)
    files = [Path(f) for f in files]
    spec = SPECS[model]
    root = Path(out_root)
    steps = []

    if spec.kind == 'manual':
        return [], [MANUAL_NOTE]

    if spec.kind == 'dct4':
        if not files:
            raise BuildError('%s: add the firmware files first (MCU + PPM)' % model)
        ppm_name = Path(nr.MODELS[model]['ppm']).name
        ppm = [f for f in files if f.name.lower() == ppm_name.lower()]
        if not ppm:
            raise BuildError('%s: no PPM file named %s among: %s'
                             % (model, ppm_name, ', '.join(f.name for f in files)))
        if len(ppm) > 1:
            raise BuildError('%s: several files named %s' % (model, ppm_name))
        steps.append(('run', [TOOLS['eka1_extract'], *files, '-o', root / 'output']))
        steps.append(('run', [TOOLS['dct4_extract'], *files, '-o', root / 'extracted']))
        steps.append(('check-rom', root / 'output' / 'rom' / 'ROM.bin'))

    elif spec.kind == 'fiasco':
        if not files:
            raise BuildError('%s: add the firmware files first (core .C0 + variant .V*)' % model)
        core = _one(files, {'.c0', '.c0r'}, 'core', model)
        stem = core.stem
        preferred = [f for f in files if f.name.lower() == (stem + '.v05').lower()]
        variants = [f for f in files if f.suffix.lower().startswith('.v') and f != core]
        if preferred:
            variant = preferred[0]
        elif len(variants) == 1:
            variant = variants[0]
        elif not variants:
            raise BuildError('%s: no variant file (.V05/.v27) among: %s'
                             % (model, ', '.join(f.name for f in files)))
        else:
            raise BuildError('%s: several variant files (%s); remove the extras'
                             % (model, ', '.join(f.name for f in variants)))
        vtag = variant.suffix.lower().lstrip('.')
        core_dir = root / 'fiasco' / 'core'
        var_dir = root / 'fiasco' / vtag
        rom_out = root / 'core' / 'ROM.bin'
        rofs_out = root / 'output' / 'rom' / 'rofs.img'
        steps.append(('run', [TOOLS['fiasco'], core, '--out', core_dir]))
        steps.append(('run', [TOOLS['fiasco'], variant, '--out', var_dir]))
        steps.append(('fiasco-inflate', core_dir, rom_out, rofs_out))
        steps.append(('rm1-nand', root / 'core' / 'nand.img', rofs_out, var_dir, spec.user_start))
        steps.append(('check-rom', rom_out))

    elif spec.kind in ('rae3', 'rae5'):
        suffix = '.130' if spec.kind == 'rae3' else '.000'
        main = _one(files, {suffix.lower()}, 'main flash', model)
        rom_out = root / 'core' / 'ROM.bin'
        steps.append(('mkdir', rom_out.parent))
        argv = [TOOLS['rae3_extract'], main, rom_out]
        if spec.kind == 'rae5':
            argv.append('--rae5')
        steps.append(('run', argv))
        steps.append(('check-rom', rom_out))

    elif spec.kind == 'ra2':
        if not files:
            raise BuildError('%s: add the flash files first (.c01/.l18/.u18...)' % model)
        steps.append(('run', [TOOLS['ra2_extract'], *files, '-o', root / 'images']))
        steps.append(('ra2-core', root / 'images', root / 'core' / 'ROM.bin'))
        steps.append(('check-rom', root / 'core' / 'ROM.bin'))

    else:  # pragma: no cover - registry bug guard
        raise BuildError('internal: unknown builder kind %r for %s' % (spec.kind, model))

    return steps, []


# ---------------------------------------------------------------------------
# execution: run the steps, streaming every line to log()
# ---------------------------------------------------------------------------

def _run(argv, log):
    cmd = [sys.executable, '-I'] + [str(a) for a in argv]
    log('+ ' + ' '.join(cmd))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, errors='replace', bufsize=1)
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            log(line.rstrip('\n'))
    finally:
        proc.stdout.close()
    rc = proc.wait()
    if rc != 0:
        raise BuildError('%s: exit %d' % (Path(str(argv[0])).name, rc))


def _check_rom(path: Path, log):
    if not path.is_file():
        raise BuildError('expected ROM at %s was not produced' % path)
    data = path.read_bytes()[:0x1000]
    if len(data) < 0x100:
        raise BuildError('%s is %d bytes, too small for an EKA1 header' % (path, len(data)))
    base = struct.unpack_from('<I', data, 0x8C)[0]
    if base != ROM_BASE:
        raise BuildError('no EKA1 ROM header (base 0x%08x at +0x8C, expected 0x%08x) in %s: '
                         'wrong core file or a failed extraction' % (base, ROM_BASE, path))
    log('ROM OK: %s (%d bytes, base 0x%08x)' % (path, path.stat().st_size, base))


def _fiasco_inflate(core_dir: Path, rom_out: Path, rofs_out: Path, log):
    hdrs = sorted(glob.glob(str(core_dir / 'SOS*CORE@*.hdr')))
    if len(hdrs) != 1:
        raise BuildError('expected one SOS*CORE@*.hdr in %s, found %d (%s)'
                         % (core_dir, len(hdrs), ', '.join(os.path.basename(h) for h in hdrs)))
    hdr = hdrs[0]
    stem, addr = hdr[:-4].rsplit('@', 1)
    bin_path = '%s@%08x.bin' % (stem, int(addr, 16) + 0x400)
    if not os.path.exists(bin_path):
        raise BuildError('%s: no matching SOS*CORE bin beside it (%s)'
                         % (hdr, os.path.basename(bin_path)))
    rom_out.parent.mkdir(parents=True, exist_ok=True)
    rofs_out.parent.mkdir(parents=True, exist_ok=True)
    _run([TOOLS['xzip_core'], hdr, bin_path, rom_out, '--rofs', rofs_out], log)


def _rm1_nand(out: Path, rofs: Path, variant_dir: Path, user_start, log):
    preferred = variant_dir / '_pre@01ae0000.bin'
    found = sorted(glob.glob(str(variant_dir / '_pre@*.bin')))
    if preferred.is_file():
        rofx = preferred
    elif len(found) == 1:
        rofx = Path(found[0])
    else:
        raise BuildError('expected the variant ROFx (one _pre@*.bin) in %s, found %d (%s)'
                         % (variant_dir, len(found),
                            ', '.join(os.path.basename(f) for f in found)))
    out.parent.mkdir(parents=True, exist_ok=True)
    argv = [TOOLS['rm1_nand'], out, '--rofs', rofs, '--rofx', rofx]
    if user_start is not None:
        argv += ['--user-start', hex(user_start)]
    _run(argv, log)


def _ra2_core(images_dir: Path, rom_out: Path, log):
    manifest = images_dir / 'manifest.json'
    if not manifest.is_file():
        raise BuildError('no manifest at %s — did ra2_extract run?' % manifest)
    entries = json.loads(manifest.read_text(encoding='utf-8'))
    cores = [e for e in entries
             if e.get('image') and len(e.get('tag', '')) > 3 and e['tag'][3] == 'C']
    if len(cores) != 1:
        raise BuildError('expected exactly one C (core) image in %s, found %d (%s)'
                         % (manifest, len(cores),
                            ', '.join('%s!%s' % (e.get('file'), e.get('tag')) for e in cores)
                            or 'none'))
    e = cores[0]
    src = images_dir / e['file'] / e['image']
    rom_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, rom_out)
    log('core image %s (%s) -> %s' % (src, e['tag'], rom_out))


def run_steps(steps, log):
    for step in steps:
        kind = step[0]
        if kind == 'run':
            _run(step[1], log)
        elif kind == 'mkdir':
            Path(step[1]).mkdir(parents=True, exist_ok=True)
            log('mkdir %s' % step[1])
        elif kind == 'copy':
            Path(step[2]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(step[1], step[2])
            log('copy %s -> %s' % (step[1], step[2]))
        elif kind == 'check-rom':
            _check_rom(Path(step[1]), log)
        elif kind == 'fiasco-inflate':
            _fiasco_inflate(Path(step[1]), Path(step[2]), Path(step[3]), log)
        elif kind == 'rm1-nand':
            _rm1_nand(Path(step[1]), Path(step[2]), Path(step[3]), step[4], log)
        elif kind == 'ra2-core':
            _ra2_core(Path(step[1]), Path(step[2]), log)
        else:  # pragma: no cover - registry bug guard
            raise BuildError('internal: unknown step %r' % (step,))


def run_build(model: str, files, out_root: Path, log) -> list:
    """Plan + execute one build. Returns the warnings (e.g. the manual-mode note)."""
    steps, warnings = plan_build(model, files, out_root)
    for w in warnings:
        log(w)
    if steps:
        log('building %s (%s) into %s' % (model, FAMILY_LABEL[SPECS[model].kind], out_root))
        run_steps(steps, log)
    return warnings


def unpack_zip(zip_path: Path, dest: Path) -> list:
    """Extract a firmware .zip into dest; return its files (junk like __MACOSX skipped)."""
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if name.endswith('/') or '__MACOSX' in name or name.endswith('.DS_Store'):
                continue
            z.extract(name, dest)
            out.append(dest / name)
    return sorted(out)


def list_models() -> None:
    for m in sorted(SPECS):
        print('%-12s %-18s %s' % (m, FAMILY_LABEL[SPECS[m].kind],
                                  codename_root(m).relative_to(ROOT)))


# ---------------------------------------------------------------------------
# the Qt window (PyQt6 imported lazily so the module stays importable headless)
# ---------------------------------------------------------------------------

# The Qt window. PyQt6 is imported optionally at module level: without it the pure
# builder logic above still imports and runs (headless hosts, tests); the window
# classes are only defined when Qt is present.
try:
    from PyQt6 import QtCore, QtGui, QtWidgets
    HAVE_QT = True
except ImportError:                      # pragma: no cover - depends on the host
    QtCore = QtGui = QtWidgets = None    # type: ignore[assignment]
    HAVE_QT = False


if HAVE_QT:
    class Worker(QtCore.QThread):
        line = QtCore.pyqtSignal(str)
        done = QtCore.pyqtSignal(bool, str)

        def __init__(self, model, files, out_root):
            super().__init__()
            self.model, self.files, self.out_root = model, files, out_root

        def run(self):
            try:
                run_build(self.model, self.files, self.out_root, self.line.emit)
                self.done.emit(True, self.model)
            except Exception as e:  # BuildError or an extractor's surprise: show it, don't die
                self.done.emit(False, '%s: %s' % (type(e).__name__, e))

    class Window(QtWidgets.QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle('Nokia firmware builder — qembian')
            self.resize(760, 560)
            self.files = []          # list[Path]
            self.worker = None

            central = QtWidgets.QWidget()
            self.setCentralWidget(central)
            lay = QtWidgets.QVBoxLayout(central)

            row = QtWidgets.QHBoxLayout()
            row.addWidget(QtWidgets.QLabel('Phone:'))
            self.model_box = QtWidgets.QComboBox()
            for m in sorted(SPECS):
                self.model_box.addItem('%s  (%s)' % (m, FAMILY_LABEL[SPECS[m].kind]),
                                       userData=m)
            self.model_box.setCurrentText('nokian70  (BB5 FIASCO)')
            self.model_box.currentIndexChanged.connect(self._model_changed)
            row.addWidget(self.model_box, 1)
            lay.addLayout(row)

            self.hint = QtWidgets.QLabel('')
            self.hint.setWordWrap(True)
            lay.addWidget(self.hint)

            lay.addWidget(QtWidgets.QLabel('Firmware files (your dump/package — read-only):'))
            self.file_list = QtWidgets.QListWidget()
            self.file_list.setAcceptDrops(True)
            self.file_list.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.DragDrop)
            lay.addWidget(self.file_list, 1)

            brow = QtWidgets.QHBoxLayout()
            for label, slot in (('Add files…', self._add_files), ('Add folder…', self._add_folder),
                                ('Add zip…', self._add_zip), ('Remove', self._remove),
                                ('Clear', self._clear)):
                b = QtWidgets.QPushButton(label)
                b.clicked.connect(slot)
                brow.addWidget(b)
            lay.addLayout(brow)

            orow = QtWidgets.QHBoxLayout()
            orow.addWidget(QtWidgets.QLabel('Output (the model\'s eka1 tree):'))
            self.out_edit = QtWidgets.QLineEdit()
            orow.addWidget(self.out_edit, 1)
            browse = QtWidgets.QPushButton('Browse…')
            browse.clicked.connect(self._browse_out)
            orow.addWidget(browse)
            lay.addLayout(orow)

            self.build_btn = QtWidgets.QPushButton('Build firmware')
            self.build_btn.clicked.connect(self._build)
            lay.addWidget(self.build_btn)

            self.status = QtWidgets.QLabel('')
            lay.addWidget(self.status)

            self.log_view = QtWidgets.QPlainTextEdit()
            self.log_view.setReadOnly(True)
            self.log_view.setFont(QtGui.QFont('Consolas', 9))
            lay.addWidget(self.log_view, 2)

            self._model_changed()
            self._log('Pick your phone, add its firmware files, then Build. '
                      'Boot it afterwards with: python eka1/tools/ngage_phone.py --model <model>')

        # -- small helpers ---------------------------------------------------
        def _log(self, s):
            self.log_view.appendPlainText(s)

        def _model(self):
            return self.model_box.currentData()

        def _set_build_enabled(self, on):
            self.build_btn.setEnabled(on)
            self.model_box.setEnabled(on)
            self.out_edit.setEnabled(on)

        def _model_changed(self):
            model = self._model()
            spec = SPECS[model]
            self.out_edit.setText(str(codename_root(model)))
            if spec.kind == 'manual':
                self.hint.setText(MANUAL_NOTE)
                self.build_btn.setEnabled(False)
            else:
                hint = spec.hint or ('add the firmware files for this model '
                                     '(see docs/windows.md step 2)')
                self.hint.setText('%s — %s. Output layout: %s'
                                  % (FAMILY_LABEL[spec.kind], hint,
                                     codename_root(model).relative_to(ROOT)))
                self.build_btn.setEnabled(True)

        def _add_paths(self, paths):
            for p in paths:
                p = Path(p)
                if p not in self.files and p.is_file():
                    self.files.append(p)
                    self.file_list.addItem(str(p))

        def _add_files(self):
            names, _ = QtWidgets.QFileDialog.getOpenFileNames(
                self, 'Firmware files', '', 'Firmware files (*);;All files (*)')
            self._add_paths(names)

        def _add_folder(self):
            d = QtWidgets.QFileDialog.getExistingDirectory(self, 'Firmware folder')
            if d:
                self._add_paths(sorted(str(p) for p in Path(d).iterdir() if p.is_file()))

        def _add_zip(self):
            name, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, 'Firmware zip', '', 'Zip archives (*.zip);;All files (*)')
            if not name:
                return
            zp = Path(name)
            dest = ROOT / 'build' / 'ngage' / 'fwbuild' / zp.stem
            try:
                got = unpack_zip(zp, dest)
            except Exception as e:
                self._log('could not unpack %s: %s' % (zp, e))
                return
            self._log('unpacked %s -> %s (%d files)' % (zp, dest, len(got)))
            self._add_paths(got)

        def _remove(self):
            for item in self.file_list.selectedItems():
                p = Path(item.text())
                if p in self.files:
                    self.files.remove(p)
                self.file_list.takeItem(self.file_list.row(item))

        def _clear(self):
            self.files.clear()
            self.file_list.clear()

        def _browse_out(self):
            d = QtWidgets.QFileDialog.getExistingDirectory(self, 'Output folder (codename tree)',
                                                           self.out_edit.text())
            if d:
                self.out_edit.setText(d)

        # drag & drop of files/folders/zips onto the list
        def dragEnterEvent(self, e):
            if e.mimeData().hasUrls():
                e.acceptProposedAction()

        def dropEvent(self, e):
            paths = []
            for u in e.mimeData().urls():
                p = Path(u.toLocalFile())
                if p.is_dir():
                    paths += [str(x) for x in sorted(p.iterdir()) if x.is_file()]
                elif p.suffix.lower() == '.zip':
                    dest = ROOT / 'build' / 'ngage' / 'fwbuild' / p.stem
                    try:
                        paths += [str(x) for x in unpack_zip(p, dest)]
                    except Exception as ex:
                        self._log('could not unpack %s: %s' % (p, ex))
                else:
                    paths.append(str(p))
            self._add_paths(paths)
            e.acceptProposedAction()

        def _build(self):
            if not self.files:
                self.status.setText('Add the firmware files first.')
                return
            out_root = Path(self.out_edit.text().strip())
            self._log('')
            self._log('--- build %s from %d file(s) -> %s'
                      % (self._model(), len(self.files), out_root))
            self._set_build_enabled(False)
            self.status.setText('Building — watch the log…')
            self.worker = Worker(self._model(), list(self.files), out_root)
            self.worker.line.connect(self._log)
            self.worker.done.connect(self._build_done)
            self.worker.start()

        def _build_done(self, ok, msg):
            self._set_build_enabled(SPECS[self._model()].kind != 'manual')
            if ok:
                self.status.setText('Done.')
                self._log('done. Boot it with: python eka1/tools/ngage_phone.py --model %s' % msg)
            else:
                self.status.setText('Failed — see the log above.')
                self._log('FAILED: %s' % msg)

def gui_main(argv=None) -> int:
    if not HAVE_QT:
        print('ngage_fwbuild: PyQt6 is not installed — run: python -m pip install PyQt6',
              file=sys.stderr)
        return 2
    app = QtWidgets.QApplication(argv if argv is not None else sys.argv)
    win = Window()
    win.show()
    return app.exec()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('files', nargs='*', help='firmware files (with --cli)')
    ap.add_argument('--model', help='phone model (see --list)')
    ap.add_argument('--out', help='output codename tree (default: the model\'s eka1/<code>)')
    ap.add_argument('--cli', action='store_true', help='build headless instead of opening the window')
    ap.add_argument('--list', action='store_true', help='list models, builders and output dirs')
    a = ap.parse_args(argv)
    if a.list:
        list_models()
        return 0
    if a.cli or a.files or a.model:
        if not a.model:
            ap.error('--model is required with firmware files / --cli')
        out_root = Path(a.out) if a.out else codename_root(a.model)
        try:
            run_build(a.model, [Path(f) for f in a.files], out_root, print)
        except BuildError as e:
            print('ngage_fwbuild: %s' % e, file=sys.stderr)
            return 1
        return 0
    return gui_main()


if __name__ == '__main__':
    sys.exit(main())
