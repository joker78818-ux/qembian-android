#!/usr/bin/env python3
"""Qembian — the whole Windows GUI app in one window (docs/windows.md): Nokia firmware
builder + phone emulator. The only external requirement is the QEMU build: drop
qemu-system-arm.exe and its DLLs into the app's bin\\ folder (or set NGAGE_QEMU, or use
the dev build in build/qemu-ngage-win/) — firmware preparation, session handling and
the phone window are all in here.

  python eka1/tools/qembian.py        # the app (Windows Python + PyQt6)
  python eka1/tools/qembian.py --check  # print where QEMU resolves from, exit 0/1

Tabs:
  Firmware — ngage_fwbuild's window (its central widget, reused): pick a phone, add
             your firmware files/folder/zip, Build -> the layout ngage_run boots from.
  Phone    — pick a phone (+ optional MMC image / factory-fresh), Boot: starts the
             ngage_sess session (as ngage_phone.main does) and embeds the real
             ngage_phone.Phone widget; Stop (or closing the app) powers it off.

QEMU resolution, session naming and the sess argv are pure functions (unit-tested
headless in tests/qembian_app_test.py); PyQt6 comes from ngage_fwbuild's optional
import, and ngage_phone is imported lazily at boot (it needs Qt).

Packaged as Qembian.exe by packaging/qembian.spec (PyInstaller, onedir; CI workflow
windows-exe.yml). Frozen, bin\\ sits beside the exe and _frozen_entry re-dispatches
the [sys.executable, tool.py, ...] subprocess calls the app makes into the bundled
tool scripts (sys.executable is the exe itself then).
"""
from __future__ import annotations

import argparse
import os
import runpy
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import ngage_fwbuild as fw          # noqa: E402  (builder registry/logic; optional Qt)
import ngage_run as nr              # noqa: E402  (MODELS + ROOT)
import ngage_sess as ns             # noqa: E402  (session daemon client)

ROOT = nr.ROOT
SESS_PY = HERE / 'ngage_sess.py'

# The tools this app shells out to as [sys.executable, tool.py, ...] subprocesses
# (ngage_fwbuild's extractors, the phone boot's ngage_sess start/stop). Frozen
# (PyInstaller), sys.executable is Qembian.exe itself, so _frozen_entry below
# re-dispatches those invocations to the bundled scripts.
FROZEN_TOOLS = {'ngage_sess.py', 'eka1_extract.py', 'dct4_extract.py', 'fiasco.py',
                'xzip_core.py', 'rm1_nand.py', 'rae3_extract.py', 'ra2_extract.py'}


def default_bin_dir() -> Path:
    """Where the QEMU build is expected: bin\\ beside the exe when frozen, else <repo>/bin."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent / 'bin'
    return ROOT / 'bin'


BIN_DIR = default_bin_dir()
QEMU_EXE = 'qemu-system-arm.exe' if os.name == 'nt' else 'qemu-system-arm'
RUNNING_STATES = ('running', 'frozen', 'paused')   # ngage_phone.main's test


# ---------------------------------------------------------------------------
# pure helpers (no Qt): QEMU resolution, phone/session naming, sess argv
# ---------------------------------------------------------------------------

def find_qemu(env=None, bin_dir=None):
    """(path, source) for the QEMU binary: $NGAGE_QEMU wins (even if the file is
    missing — an explicit choice is reported, not silently overridden), then
    <bin_dir>/qemu-system-arm[.exe] if it exists, then ngage_run's dev default."""
    env = os.environ if env is None else env
    v = env.get('NGAGE_QEMU')
    if v:
        return Path(v), 'NGAGE_QEMU'
    cand = Path(bin_dir if bin_dir is not None else BIN_DIR) / QEMU_EXE
    if cand.is_file():
        return cand, 'bin'
    dev = Path(nr.QEMU)
    if dev.is_file():
        return dev, 'dev build'
    return None, ''


def phone_session_name(phone: str) -> str:
    return 'phone-' + phone           # ngage_phone.main's naming


def flash_path(phone: str) -> Path:
    return ROOT / 'build' / 'ngage' / 'phones' / (phone + '.flash')


def effective_phone(model: str, text: str) -> str:
    """The phone (flash-file) name: what the user typed, else the model's name."""
    return text.strip() or model


def sess_start_argv(model: str, phone: str, mmc: str = '') -> list:
    """The ngage_sess start argv ngage_phone.main spawns (kept byte-compatible)."""
    argv = [sys.executable, str(SESS_PY), '-s', phone_session_name(phone), 'start',
            '--model', model, '--flash', str(flash_path(phone))]
    if mmc:
        argv += ['--mmc', os.path.abspath(mmc)]
    return argv


def sess_stop_argv(phone: str) -> list:
    return [sys.executable, str(SESS_PY), '-s', phone_session_name(phone), 'stop']


def session_running(session: str) -> bool:
    """ngage_phone.main's probe: the daemon answers status with a running state."""
    try:
        return ns.call(session, {'op': 'status'}, 2)['state'] in RUNNING_STATES
    except (OSError, KeyError, TypeError):
        return False


# ---------------------------------------------------------------------------
# the Qt window (only defined when ngage_fwbuild found PyQt6)
# ---------------------------------------------------------------------------

QtCore, QtGui, QtWidgets = fw.QtCore, fw.QtGui, fw.QtWidgets
HAVE_QT = fw.HAVE_QT

if HAVE_QT:

    class PhoneTab(QtWidgets.QWidget):
        """Boot/stop a phone: sess session + the embedded ngage_phone.Phone widget."""

        def __init__(self):
            super().__init__()
            self.phone_widget = None
            self.started = False
            self.session = None

            lay = QtWidgets.QVBoxLayout(self)
            row = QtWidgets.QHBoxLayout()
            row.addWidget(QtWidgets.QLabel('Phone:'))
            self.model_box = QtWidgets.QComboBox()
            for m in sorted(nr.MODELS):
                self.model_box.addItem(m, userData=m)
            self.model_box.setCurrentIndex(self.model_box.findData('nokian70'))
            self.model_box.currentIndexChanged.connect(self._model_changed)
            row.addWidget(self.model_box)
            row.addWidget(QtWidgets.QLabel('Name (saved flash):'))
            self.name_edit = QtWidgets.QLineEdit()
            row.addWidget(self.name_edit, 1)
            row.addWidget(QtWidgets.QLabel('Scale:'))
            self.scale_spin = QtWidgets.QSpinBox()
            self.scale_spin.setRange(1, 4)
            self.scale_spin.setValue(2)
            row.addWidget(self.scale_spin)
            lay.addLayout(row)

            row = QtWidgets.QHBoxLayout()
            row.addWidget(QtWidgets.QLabel('MMC image (optional):'))
            self.mmc_edit = QtWidgets.QLineEdit()
            row.addWidget(self.mmc_edit, 1)
            browse = QtWidgets.QPushButton('Browse…')
            browse.clicked.connect(self._browse_mmc)
            row.addWidget(browse)
            self.fresh_check = QtWidgets.QCheckBox('Factory-fresh (forget the saved flash)')
            row.addWidget(self.fresh_check)
            lay.addLayout(row)

            row = QtWidgets.QHBoxLayout()
            self.boot_btn = QtWidgets.QPushButton('Boot phone')
            self.boot_btn.clicked.connect(self._boot)
            row.addWidget(self.boot_btn)
            self.stop_btn = QtWidgets.QPushButton('Stop')
            self.stop_btn.setEnabled(False)
            self.stop_btn.clicked.connect(self._stop)
            row.addWidget(self.stop_btn)
            self.status_label = QtWidgets.QLabel('')
            row.addWidget(self.status_label, 1)
            lay.addLayout(row)

            self.display = QtWidgets.QWidget()
            self.display_lay = QtWidgets.QVBoxLayout(self.display)
            self.display_lay.setContentsMargins(0, 0, 0, 0)
            self.placeholder = QtWidgets.QLabel(
                'No phone booted.\nPick a model (and make sure its firmware is built — '
                'see the Firmware tab), then press “Boot phone”.')
            self.placeholder.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.display_lay.addWidget(self.placeholder)
            lay.addWidget(self.display, 1)
            self._model_changed()

        # -- helpers ---------------------------------------------------------
        def _model(self):
            return self.model_box.currentData()

        def _model_changed(self):
            self.name_edit.setPlaceholderText(self._model())
            if self.phone_widget is None:
                self.status_label.setText(
                    'firmware expected at %s' % fw.codename_root(self._model()).relative_to(ROOT))

        def _browse_mmc(self):
            name, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, 'MMC card image (E:)', '',
                'MMC images (*.img *.mmc *.bin);;All files (*)')
            if name:
                self.mmc_edit.setText(name)

        def _set_running_ui(self, running):
            self.boot_btn.setEnabled(not running)
            self.stop_btn.setEnabled(running)
            self.model_box.setEnabled(not running)
            self.name_edit.setEnabled(not running)
            self.scale_spin.setEnabled(not running)
            self.fresh_check.setEnabled(not running)
            self.mmc_edit.setEnabled(not running)

        # -- boot/stop (mirrors ngage_phone.main's lifecycle) -----------------
        def _boot(self):
            if self.phone_widget is not None:
                return
            model = self._model()
            phone = effective_phone(model, self.name_edit.text())
            session = phone_session_name(phone)
            qemu, _src = find_qemu()
            if qemu is None or not qemu.is_file():
                self.status_label.setText(
                    'QEMU not found — put the Windows QEMU build (qemu-system-arm.exe '
                    'and its DLLs) in %s\\ (or set NGAGE_QEMU), then Refresh.' % BIN_DIR)
                return
            env = dict(os.environ)
            env['NGAGE_QEMU'] = str(qemu)
            flash = flash_path(phone)
            flash.parent.mkdir(parents=True, exist_ok=True)
            running = session_running(session)
            started = False
            if running and self.fresh_check.isChecked():
                subprocess.run(sess_stop_argv(phone), env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                running = False
            if self.fresh_check.isChecked() and flash.exists():
                flash.unlink()
            if not running:
                r = subprocess.run(sess_start_argv(model, phone, self.mmc_edit.text().strip()),
                                   env=env, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True, errors='replace')
                if r.returncode != 0:
                    tail = (r.stderr or '').strip().splitlines()
                    self.status_label.setText('boot failed: %s'
                                              % (tail[-1] if tail else 'ngage_sess start failed'))
                    return
                started = True
            import ngage_phone as nph        # lazy: needs Qt (present in the window)
            w = nph.Phone(session, self.scale_spin.value(), model)
            self.display_lay.removeWidget(self.placeholder)
            self.placeholder.hide()
            self.display_lay.addWidget(w)
            self.phone_widget = w
            self.started = started
            self.session = session
            self._set_running_ui(True)
            self.status_label.setText(
                '%s running (session %s%s) — first boot formats C: (blank screen is normal)'
                % (model, session, '' if started else ', already running'))

        def _stop(self):
            if self.phone_widget is None:
                return
            phone = effective_phone(self._model(), self.name_edit.text())
            w, self.phone_widget = self.phone_widget, None
            self.display_lay.removeWidget(w)
            w.deleteLater()
            self.display_lay.addWidget(self.placeholder)
            self.placeholder.show()
            if self.started and self.session:
                subprocess.run(sess_stop_argv(phone), stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            self.started = False
            self.session = None
            self._set_running_ui(False)
            self.status_label.setText('Stopped.')

        def shutdown(self):
            """App closing: power the phone off if we booted it (ngage_phone.main's rule)."""
            if self.phone_widget is not None:
                self._stop()


    class QembianWindow(QtWidgets.QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle('Qembian')
            self.resize(900, 640)

            central = QtWidgets.QWidget()
            self.setCentralWidget(central)
            lay = QtWidgets.QVBoxLayout(central)

            row = QtWidgets.QHBoxLayout()
            self.qemu_label = QtWidgets.QLabel('')
            row.addWidget(self.qemu_label, 1)
            refresh = QtWidgets.QPushButton('Refresh')
            refresh.clicked.connect(self._refresh_qemu)
            row.addWidget(refresh)
            lay.addLayout(row)

            self.tabs = QtWidgets.QTabWidget()
            # Firmware tab: ngage_fwbuild's window, reused whole (its central widget is
            # reparented into the tab; keep the shell alive so nothing is GC'd).
            self._fw_shell = fw.Window()
            self.tabs.addTab(self._fw_shell.centralWidget(), 'Firmware')
            self.phone_tab = PhoneTab()
            self.tabs.addTab(self.phone_tab, 'Phone')
            lay.addWidget(self.tabs, 1)
            self._refresh_qemu()

        def _refresh_qemu(self):
            qemu, src = find_qemu()
            if qemu is not None and qemu.is_file():
                self.qemu_label.setText('QEMU: %s  (%s)' % (qemu, src))
            elif qemu is not None:
                self.qemu_label.setText('QEMU: %s (%s) — file missing!' % (qemu, src))
            else:
                self.qemu_label.setText(
                    'QEMU not found — put qemu-system-arm.exe + DLLs in %s\\ '
                    '(or set NGAGE_QEMU).' % BIN_DIR)

        def closeEvent(self, e):
            self.phone_tab.shutdown()
            super().closeEvent(e)


def gui_main(argv=None) -> int:
    if not HAVE_QT:
        print('qembian: PyQt6 is not installed — run: python -m pip install PyQt6',
              file=sys.stderr)
        return 2
    app = QtWidgets.QApplication(argv if argv is not None else sys.argv)
    win = QembianWindow()
    win.show()
    return app.exec()


def _frozen_entry(argv) -> int | None:
    """Frozen re-dispatch (see FROZEN_TOOLS): argv[1] (after an optional -I) names a
    bundled tool script + its args -> run it in-process via runpy with sys.argv set
    as the desktop subprocess would see it, and return its exit code. None = not a
    tool invocation, proceed as the Qembian app."""
    args = list(argv[1:])
    if args and args[0] == '-I':
        args = args[1:]
    if not args:
        return None
    tool = Path(args[0])
    if tool.name not in FROZEN_TOOLS or not tool.is_file():
        return None
    sys.argv = [str(tool), *args[1:]]
    try:
        runpy.run_path(str(tool), run_name='__main__')
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    return 0


def main(argv=None) -> int:
    if getattr(sys, 'frozen', False):
        rc = _frozen_entry(sys.argv if argv is None else argv)
        if rc is not None:
            return rc
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--check', action='store_true',
                    help='print where the QEMU binary resolves from; exit 0 if found, else 1')
    a = ap.parse_args(argv)
    if a.check:
        qemu, src = find_qemu()
        if qemu is not None and qemu.is_file():
            print('QEMU: %s (%s)' % (qemu, src))
            return 0
        print('QEMU not found: put qemu-system-arm.exe + DLLs in %s\\, set NGAGE_QEMU, '
              'or build with scripts/build-qemu-ngage-win.sh (dev build)' % BIN_DIR)
        return 1
    return gui_main()


if __name__ == '__main__':
    sys.exit(main())
