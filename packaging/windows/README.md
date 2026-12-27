# Windows installer

`package.py` takes a 64-bit MSYS2 UCRT64 Release build and produces an
unsigned, per-user NSIS installer. It needs the Windows port of the client and
daemon; it does not build them itself.

## Inputs

Use a clean directory populated by a trusted builder. Use the same UCRT64
Qt 5.15 kit for building and packaging. Its DLLs take precedence over DLLs
in the release directory.

```text
release/
  neroshop.exe         GUI dynamically linked to Qt5Quick.dll
  neroshopd.exe        local daemon
  *.dll                other imported libraries absent from the kit
  tor/
    tor.exe            verified Windows x86-64 Tor distribution
    *.dll              its private runtime libraries
  licenses/
    *.txt              redistribution notices for bundled dependencies
```

Supply the applicable notices for Qt, fonts, Tor and all other distributed
libraries. Verify the binaries and their provenance before packaging. The
script checks PE architecture and ordinary DLL imports with `objdump`. It
cannot verify signatures, compatibility with the source revision, every
dynamically loaded library or completeness of the notices. It includes the
repository license and Font Awesome notice separately. Keep personal data
and test profiles outside the input directory.

## Local packaging

Use a clean Windows system. DLLs found in System32 are treated as part of
Windows and omitted from the installer. Install NSIS 3, then open an MSYS2
UCRT64 shell and install the packages listed in
`.github/workflows/windows-installer.yml`. In the repository root, run

```bash
python -B packaging/windows/test_package.py
python -B packaging/windows/package.py release
(cd dist && sha256sum -c neroshop-windows-x86_64-setup.exe.sha256)
```

Use `--qmake` and `--makensis` for nonstandard tool locations. The installer
is `dist/neroshop-windows-x86_64-setup.exe`. After installation, launch
neroshop from the Start menu. The shortcut sets the working directory to
`%LOCALAPPDATA%\Programs\neroshop` so that the daemon can find
`tor/tor.exe`. The installer and uninstaller stop neroshop, neroshopd and tor
when they run from that folder. Removal uses an explicit file list and leaves
user data alone.

## GitHub Actions

The **Windows installer** workflow builds neroshop and neroshopd with MSYS2,
adds the Tor expert bundle (checked against its published SHA-256) and the
license files of the MSYS2 packages and vendored sources, and builds the installer. A second
Windows runner then runs `packaging/windows/test-install.ps1`: silent install,
start from the install folder with outbound traffic of the installed programs
blocked, register a throwaway account, install over the running daemon and
silent uninstall.

The hosted runners have no OpenGL 2.0. Qt Quick would only show a "Failed to
create OpenGL context" box there, so the client switches to Qt's software
renderer on such machines (virtual machines without 3D acceleration too).
Graphical effects are not drawn by that renderer, so banners have square
corners there. The installer and the uninstaller stop neroshop, neroshopd and
tor if they run from the install folder. The install test also creates
a throwaway wallet and account.
