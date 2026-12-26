# NeroShop on Ubuntu 22.04 amd64

Start with a clean checkout on Jammy with the Ubuntu universe repository enabled.
Run these commands from the repository root. The APT and submodule steps need
network access. The build and packaging steps run as a regular user.

```sh
sudo apt-get update
sudo xargs -a packaging/linux/build-deps.txt apt-get install -y --no-install-recommends
git submodule update --init --recursive -- external/monero-cpp
packaging/linux/build-deb.sh
packaging/linux/verify-deb.sh dist/*.deb
```

This checkout vendors the other required sources. Only initialize monero-cpp
and its submodules. The unused curl gitlink lacks a URL in `.gitmodules`.
The Debian build uses Ubuntu's shared system libraries, including Unbound.
It builds Monero as static archives under `external/monero-cpp/external/monero-project/build/release`,
the external libraries in `cmake-build-external/`, and NeroShop in `build/`.

Set `CMAKE_BUILD_PARALLEL_LEVEL=1` on memory-constrained machines. The default
is two jobs. To repackage a completed Release build with GUI and daemon enabled
and CLI disabled, run `packaging/linux/build-deb.sh --package-only`.
Set `NEROSHOP_DEB_VERSION` to override `0.1.0~alpha`. A rebuild of the same
version replaces its file in `dist/`.

The **Ubuntu 22.04 package** workflow builds the package in a Jammy container,
uploads it, and then runs `packaging/linux/test-install.sh` on a second runner.
That script installs the package in a plain `ubuntu:22.04` container with
`--no-install-recommends`, starts `neroshopd` and the client, creates a
throwaway wallet, registers, takes screenshots of each page under Xvfb and
removes the package again. The programs run with `--network none`, so nothing
reaches the Tor network. It needs only Docker and can be run locally:

```sh
packaging/linux/test-install.sh dist/*.deb shots
```

To install one package, run `sudo apt install ./dist/neroshop_0.1.0~alpha_amd64.deb`
with the filename you built. APT resolves Qt 5, QML modules, image plugins,
Tor and the other runtime dependencies. The GUI embeds its QML, fonts, shaders
and images via `qml.qrc`. Start it with `neroshop` or its desktop entry.
The launcher changes to `/usr/lib/neroshop` so the GUI finds `./neroshopd`.
The daemon is also available on the command line as `neroshopd`.

