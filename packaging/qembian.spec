# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Qembian.exe (onedir, windowed).

Build on Windows:  pyinstaller --noconfirm packaging/qembian.spec
  -> dist/Qembian/Qembian.exe + _internal/...
Put the QEMU Windows build (qemu-system-arm.exe + DLLs) in dist/Qembian/bin/ — that is
the exe's only external requirement (see qembian.default_bin_dir). The firmware trees
the app builds land under _internal/eka1/<code>/ (the bundle mirrors the repo layout,
which is where ngage_run's ROOT resolves in the frozen app). The extractor scripts the
app shells out to ship as data files with their repo-relative layout intact, and the
frozen entry in qembian.py re-dispatches those subprocess calls to them via runpy.
CI: .github/workflows/windows-exe.yml.
"""
import glob
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))  # noqa: F821 - SPECPATH is PyInstaller's

datas = []
for pat in ('eka1/tools/*.py',          # ngage_sess.py + the extractor scripts (runpy targets)
            'eka1/dct4_extract.py',
            'tools/fiasco.py',
            'src/qemu-ngage/*.txt'):    # ISI reply tables MODELS passes to the boards
    for f in sorted(glob.glob(os.path.join(ROOT, pat))):
        datas.append((f, os.path.relpath(os.path.dirname(f), ROOT)))

a = Analysis(
    [os.path.join(ROOT, 'eka1/tools/qembian.py')],
    pathex=[os.path.join(ROOT, 'eka1/tools')],
    binaries=[],
    datas=datas,
    # ngage_phone is imported lazily at boot; name the app-local modules explicitly
    hiddenimports=['ngage_phone', 'ngage_sess', 'ngage_run', 'ngage_fwbuild'],
    hookspath=[],
    hooksconfig={},
    excludes=['tkinter'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Qembian',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,              # windowed GUI app (no console window)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Qembian',
)
