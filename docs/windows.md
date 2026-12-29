# qembian on Windows

The EKA1 phones (N-Gage, 6600, 6630, N70, 9210/9500, P800/P910i, ...: everything on the
`src/qemu-ngage` boards) build and run natively on Windows, with the same phone window as on
Linux. The EKA2/Syborg side (the composed-ROM phones, the hosted kernel, the GL server) is
still Linux-only: its toolchains are the podman containers in `container/`.

## Build the QEMU binary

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
(the `curl` download of the tarball and QEMU's meson wraps). CI does the same build on every
relevant change (`.github/workflows/windows-qemu-ngage.yml`) and attaches the exe as the
`qemu-system-arm-win64` artifact.

## Run a phone

The tools (`eka1/tools/ngage_phone.py`, `ngage_sess.py`, `ngage_run.py`) are plain Python +
PyQt6 and run under a Windows Python 3.11+:

```sh
python -m pip install PyQt6
python eka1/tools/ngage_phone.py --model ngageqd
python eka1/tools/ngage_phone.py --model nokia6630
```

Run them **from the repo root** (they resolve `build/` relative to it), and keep the clone
path reasonably short: QEMU's QMP/monitor sockets are AF_UNIX (Windows 10 1607+), whose path
limit the tools work around with repo-relative paths — a very deep clone path can still hit
it. The exe is found at `build/qemu-ngage-win/build/qemu-system-arm.exe` by default;
`NGAGE_QEMU` overrides it (e.g. an exe downloaded from the CI artifact).

First boot formats C: before anything appears (a blank/white screen, slow under emulation):
see "First boot is slow" in [eka1-ngage.md](eka1-ngage.md). Later boots are fast, and the
phone keeps its flash between runs (`build/ngage/phones/<name>.flash`).

Notes and limits on Windows:

- Sessions: `ngage_sess.py`'s daemon control channel is TCP loopback (port in
  `build/ngage/sess-<name>/ctl.port`); QMP and the monitor are AF_UNIX sockets as on Linux.
  The `cpu` op is Linux-only (it reads `/proc`).
- Audio: the build has QEMU's Windows audio backends (WASAPI); whether a phone makes sound
  is the board's business, as on Linux.
- Sound good practice: stop a session (`ngage_sess.py stop`) before starting it again —
  a still-running QEMU keeps its socket names bound.
