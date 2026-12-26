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

The manual **Ubuntu 22.04 package** workflow uses a Jammy container and uploads
the unsigned package as a workflow artifact. Verification checks the two ELF
binaries, desktop entries, launcher and icon, and asks APT to simulate installation.
It does not start the programs or test wallet or network operations.

To install one package, run `sudo apt install ./dist/neroshop_0.1.0~alpha_amd64.deb`
with the filename you built. APT resolves Qt 5, QML modules, image plugins,
Tor and the other runtime dependencies. The GUI embeds its QML, fonts, shaders
and images via `qml.qrc`. Start it with `neroshop` or its desktop entry.
The launcher changes to `/usr/lib/neroshop` so the GUI finds `./neroshopd`.
The daemon is also available on the command line as `neroshopd`.
