# Booting a phone on Windows

The EKA1 phones (N-Gage, 6600, 6630, N70, 9210/9500, P800/P910i, ...: everything on the
`src/qemu-ngage` boards) build and run natively on Windows, with the same phone window as on
Linux. The EKA2/Syborg side (the composed-ROM phones, the hosted kernel, the GL server) is
still Linux-only: its toolchains are the podman containers in `container/`.

This guide takes you from a fresh clone to a booted phone: build the emulator (step 1),
supply your phone's firmware (step 2), install the Python window (step 3), boot (step 4).
Steps 5–7 cover controls, headless sessions and Windows-specific troubleshooting.

**Fastest path — the all-in-one app.** `eka1/tools/qembian.py` is the whole thing in one
window (firmware builder + phone emulator) and its only requirement is the QEMU build:
build it (step 1) or download the CI artifact, put `qemu-system-arm.exe` and its DLLs in
the repo's `bin\` folder, install Python + PyQt6 (step 3), then run
`python eka1/tools/qembian.py`. The **Firmware** tab does step 2 for you; the **Phone**
tab boots the result (booting from a dev build in `build/qemu-ngage-win\` or
`NGAGE_QEMU` also work). `--check` prints where QEMU resolves from. Prefer the manual
steps? They still work exactly as below.

**Or take the exe:** the `windows-exe` workflow builds `Qembian.exe` with PyInstaller
(`packaging/qembian.spec`) and attaches the `Qembian-win64` artifact — unzip it, drop a
QEMU build into its `bin\` folder, run `Qembian.exe`. No Python needed on the target
machine (the firmware trees it builds live under `_internal\eka1\` in the bundle).

## 1. Build the QEMU binary

In an **MSYS2 UCRT64** shell (install MSYS2 from <https://www.msys2.org>, then; UCRT64
because the MINGW64 repo no longer carries e.g. pixman):

```sh
pacman -S mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-meson mingw-w64-ucrt-x86_64-ninja \
          mingw-w64-ucrt-x86_64-pkgconf mingw-w64-ucrt-x86_64-glib2 \
          mingw-w64-ucrt-x86_64-pixman mingw-w64-ucrt-x86_64-zlib mingw-w64-ucrt-x86_64-python \
          curl xz patch git diffutils
scripts/build-qemu-ngage-win.sh
```

Output: `build/qemu-ngage-win/build/qemu-system-arm.exe`, with the MinGW runtime DLLs it
needs copied beside it (keep them together when copying the exe elsewhere). The script is
the Windows twin of `scripts/build-qemu-ngage.sh`: same QEMU 11.1.3 tarball from
`sources.lock`, same board overlay and patches, own build tree. The first run needs network
(the `curl` download of the tarball and QEMU's meson wraps). If you'd rather not build:
CI does the same build on every relevant change (`.github/workflows/windows-qemu-ngage.yml`)
and attaches the exe + DLLs as the `qemu-system-arm-win64` artifact — download it under
`build/qemu-ngage-win/build/` (or point `NGAGE_QEMU` at it, see step 3).

## 2. Provide your phone's firmware

The emulator boots a real phone ROM, so **you supply the firmware files** (your own dump of
your phone; nothing firmware-related is in this repo). The tools look for two things per
model: the ROM image (`ROM.bin`, passed to QEMU as `-bios`) and the PPM/language segments.
Where they must live (paths relative to the repo root):

**Layout A — `output/rom/ROM.bin` + one extracted PPM file:**

| `--model` | ROM | PPM |
|---|---|---|
| `ngage` | `eka1/nem4/output/rom/ROM.bin` | `eka1/nem4/extracted/nem440.326` |
| `ngageqd` | `eka1/rh29/output/rom/ROM.bin` | `eka1/rh29/extracted/RH2941.026` |
| `nokia3650` | `eka1/nhl8/output/rom/ROM.bin` | `eka1/nhl8/extracted/NHL83041.726` |
| `nokia3660` | `eka1/nhl8x/output/rom/ROM.bin` | `eka1/nhl8x/extracted/NHL83050.826` |
| `nokia6600` | `eka1/nhl10/output/rom/ROM.bin` | `eka1/nhl10/extracted/NHL105530.26` |
| `nokia3230` | `eka1/rm51/output/rom/ROM.bin` | `eka1/rm51/extracted/RM51PE507170.26` |
| `nokia7610` | `eka1/rh51/output/rom/ROM.bin` | `eka1/rh51/extracted/RH51PE706420.26` |
| `nokia6670` | `eka1/rh67/output/rom/ROM.bin` | `eka1/rh67/extracted/RH67PE706420.26` |
| `nokia6260` | `eka1/rm25/output/rom/ROM.bin` | `eka1/rm25/extracted/RM25PE505360.26` |
| `nokia7650` | `eka1/nhl2/output/rom/ROM.bin` | `eka1/nhl2/extracted/NHL23250.677` |

**Layout B — `core/ROM.bin` + a directory of PPM segments:**

| `--model` | ROM | PPM (directory) |
|---|---|---|
| `nokia6630` | `eka1/rm1/core/ROM.bin` | `eka1/rm1/core` |
| `nokia6680` | `eka1/rm36/core/ROM.bin` | `eka1/rm36/core` |
| `nokian70` | `eka1/rm84/core/ROM.bin` | `eka1/rm84/core` |
| `nokian72` | `eka1/rm180/core/ROM.bin` | `eka1/rm180/core` |
| `nokian90` | `eka1/rm42/core/ROM.bin` | `eka1/rm42/core` |
| `nokia9210` | `eka1/rae3/core/ROM.bin` | `eka1/rae3/core` |
| `nokia9210i` | `eka1/rae5/core/ROM.bin` | `eka1/rae5/core` |
| `nokia9300` | `eka1/rae6/core/ROM.bin` | `eka1/rae6/images` |
| `nokia9300i` | `eka1/ra8/core/ROM.bin` | `eka1/ra8/images` |
| `nokia9500` | `eka1/ra2/core/ROM.bin` | `eka1/ra2/images` |
| `nokia7710` | `eka1/rm12/core/ROM.bin` | `eka1/rm12/images` |
| `p800` | `eka1/p800/core/ROM.bin` | `eka1/p800` |
| `p900` | `eka1/p900/core/ROM.bin` | `eka1/p900` |
| `p910i` | `eka1/p910i/core/ROM.bin` | `eka1/p910i` |

The phone window always uses these default paths. (The headless tools `ngage_sess.py` /
`ngage_run.py` additionally accept `--rom`/`--ppm` overrides.)

**Shortcut: the firmware builder app does step 2 for you.** `eka1/tools/ngage_fwbuild.py`
is a small Qt window (same PyQt6 as the phone window): pick the phone, add your firmware
files (or the folder/zip they came in), press **Build firmware** — it runs the same
extractors the bring-up docs use (`eka1_extract`/`dct4_extract` for DCT4 phones,
`fiasco`+`xzip_core`+`rm1_nand` for the BB5 FIASCO phones, `rae3_extract`/`ra2_extract` for
the Communicators) and writes the layout above, verifying the ROM header on the way. The
UIQ phones (P800/P900/P910i) are not automated yet (their `tools/fw/semc.py` flow is
manual, see the app's note). It also runs headless:
`python eka1/tools/ngage_fwbuild.py --list` shows every model's builder and output tree.
CI (`.github/workflows/windows-fwbuild.yml`) tests it on `windows-latest` — including a
smoke test that opens the real window under offscreen Qt.

## 3. Install Python for the phone window

The window (`eka1/tools/ngage_phone.py`) is plain Python + PyQt6. Install **Python 3.11+**
from <https://www.python.org> (tick "Add python.exe to PATH" in the installer; the bare
`python` that opens the Microsoft Store is a stub, not an interpreter), then once:

```sh
python -m pip install PyQt6
```

Run everything **from the repo root** — the tools resolve `build/` relative to it. Keep the
clone path short (e.g. `C:\qembian`): QEMU's QMP/monitor sockets are AF_UNIX (Windows 10
1607+), whose path-length limit a deep clone path can still hit; the tools already work
around it with repo-relative paths. The exe is found at
`build/qemu-ngage-win/build/qemu-system-arm.exe` by default; set `NGAGE_QEMU` to override
(e.g. an exe from the CI artifact).

## 4. Boot the phone

```sh
python eka1/tools/ngage_phone.py --model ngageqd
python eka1/tools/ngage_phone.py --model nokia6630
python eka1/tools/ngage_phone.py --model nokian70 --scale 3
```

A window with the phone appears and the firmware starts booting. Things to expect:

- **First boot is slow — that is not a hang.** A factory-fresh phone formats its C: drive
  before anything is drawn: a blank or white screen for ~40 s (N-Gage QD) up to ~3 minutes
  (7610/6670), per-model timings in [eka1-ngage.md](eka1-ngage.md) ("First boot is slow").
  Afterwards the phone may ask for the date/time — press **Enter** (select) to accept.
- **The phone remembers itself.** Settings and C: live in
  `build/ngage/phones/<model>.flash`, so later boots take seconds. `--fresh` forgets it
  (back to a factory-fresh first boot), `--phone NAME` keeps a second, independent phone
  of the same model (`NAME.flash`), `--scale N` zooms the window, `--keep` leaves the
  session running when you close the window.
- **Closing the window powers the phone off** (and stops its emulator session, unless
  `--keep`).

## 5. Controls

Click/tap the drawn keypad in the window, or use your real keyboard:

| PC keyboard | Phone |
|---|---|
| Arrow keys | joystick / d-pad directions |
| Enter | select (joystick press) |
| 0–9, A–Z | keypad digits and letters |
| Backspace | edit / clear (the C key) |
| Esc | back / end |
| F1–F12 | the model's softkeys and function keys (meaning varies by model) |
| `*`, `#`, Shift | `*`, `#`, shift keys |

The exact F-key meaning follows the phone in the window (e.g. on the N-Gage QD they are the
A–E game keys); when in doubt, click the on-screen keypad.

## 6. Without the window: sessions

`eka1/tools/ngage_sess.py` runs the same phone headless and drives it from the command line
(this is also what the window uses underneath):

```sh
python eka1/tools/ngage_sess.py -s main --model ngageqd start   # boot in the background
python eka1/tools/ngage_sess.py -s main shot                    # screenshot into the session dir
python eka1/tools/ngage_sess.py -s main pause                   # freeze / cont = resume
python eka1/tools/ngage_sess.py -s main stop                    # power off
```

A session lives in `build/ngage/sess-<name>/`: `qemu.log`, the UART logs (`serial`,
`serial2`, `serial3`), `crash-N/` dumps, and the control endpoint — TCP loopback on
Windows (port in `ctl.port`; QMP and the monitor are AF_UNIX sockets as on Linux). Stop a
session before starting it again: a still-running QEMU keeps its socket names bound. The
`cpu` op is Linux-only (it reads `/proc`). Audio uses QEMU's Windows backends (WASAPI);
whether a phone makes sound is the board's business, as on Linux.

## 7. Troubleshooting

- **`python` opens the Microsoft Store / "not recognized"** — you don't have a real Python
  on PATH. Reinstall from python.org with "Add to PATH" ticked, or use the `py -3` launcher
  (`py -3 eka1/tools/ngage_phone.py --model ngageqd`).
- **Window opens and immediately vanishes / nothing boots** — almost always the firmware
  files aren't where step 2 says (the window itself starts fine; QEMU fails on `-bios`).
  Check the paths for your `--model`, and peek at the session's `serial` log under
  `build/ngage/sess-<name>/` for how far it got.
- **A copied exe says a DLL is missing** — keep every `*.dll` the build copied next to
  `qemu-system-arm.exe` (or run the one in `build/qemu-ngage-win/build/`).
- **Black/white screen "forever"** — first boot formatting C: (step 4). If it lasts far
  beyond the per-model time in [eka1-ngage.md](eka1-ngage.md), try `--fresh` once; if a
  *later* boot goes blank instantly, the saved flash may be mid-write from a killed
  session — `--fresh` resets it.
- **Socket / "address in use" errors on start** — a previous session is still running.
  Either close its window, or `python eka1/tools/ngage_sess.py stop` (add `-s NAME` if you
  named it), then boot again.
- **AF_UNIX / path-too-long errors** — move the clone to a short path like `C:\qembian`
  and run from there.
- **SmartScreen warns about the downloaded exe** — that's the unsigned CI artifact;
  "More info → Run anyway" if you trust it. A self-built exe doesn't trigger it.
- **No sound / crackling** — WASAPI is QEMU's Windows backend; sound output is
  board-dependent, exactly as on Linux.
