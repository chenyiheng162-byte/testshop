# Windows installer

The packager takes an existing 64-bit MSYS2 UCRT64 Release build and produces
an unsigned, per-user NSIS installer. It does not build the application from
source. The repository currently has no Windows build producing these inputs.

The native port still needs work. For example, `src/core/network/socks5_client.cpp`
includes POSIX socket headers unconditionally. Socket creation in
`src/core/protocol/transport/client.cpp` and the address constructor's
`init_socket` in `server.cpp` are guarded by `__gnu_linux__`.
`src/gui/daemon_manager.cpp` checks for a running daemon with `pgrep`.
The release producer needs a working Windows build that handles these paths,
starts the daemon without Unix tools and embeds `qml.qrc`.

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
`tor/tor.exe`. Close the application and daemon before reinstalling or
uninstalling. Removal uses an explicit file list and leaves user data alone.

## GitHub Actions

Run **Windows installer** manually. Leaving `run_id` empty builds a small Qt
fixture and checks its installation, QML imports, image readers and removal
on the runner. This mode never uploads an installer.

For a real installer, a trusted Windows build workflow must first upload the
directory above, for example with this final step on a push or manual run

```yaml
- uses: actions/upload-artifact@v4
  with:
    name: neroshop-ucrt64-release
    path: release/
    if-no-files-found: error
```

Select the same commit and enter the successful producer's numeric run ID.
The workflow checks the repository, event and commit, downloads the named
artifact, and uploads the installer and SHA-256 file as a workflow artifact.
It neither launches the supplied applications nor publishes a release.
Verify the real installer on a clean Windows system before distributing it.
