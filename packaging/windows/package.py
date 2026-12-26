"""Build a per-user NSIS installer from a trusted UCRT64 release directory."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MODULES = (
    "Qt/labs/platform", "QtGraphicalEffects", "QtQml/Models.2", "QtQuick.2",
    "QtQuick/Controls", "QtQuick/Controls.2", "QtQuick/Dialogs", "QtQuick/Layouts",
    "QtQuick/Shapes", "QtQuick/Templates.2", "QtQuick/Window.2",
)
SETUP = "neroshop-windows-x86_64-setup.exe"


def output(*args):
    return subprocess.check_output(args, text=True, errors="replace",
                                   env={**os.environ, "LC_ALL": "C"}).strip()


def dependencies(file):
    # Read the import table without executing an input or loading its DLLs.
    info = output("objdump", "-p", file)
    if not re.search(r"file format pei-x86-64\b", info):
        raise ValueError(f"{file} is not a Windows x86-64 binary")
    return re.findall(r"DLL Name:\s*([^\r\n]+)", info)


def check_name(name):
    # File names also appear in quoted NSIS instructions.
    if not re.fullmatch(r"[A-Za-z0-9_.+ ()@-]+", name) or name.endswith((" ", ".")):
        raise ValueError(f"Unsafe file name: {name!r}")


def check_path(path):
    if not path.exists():
        raise ValueError(f"Missing runtime path: {path}")
    if path.is_symlink() or (getattr(path.lstat(), "st_file_attributes", 0)
                             & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"Refusing linked path: {path}")


def copy(source, target):
    check_name(target.name)
    if not source.is_file() or not source.stat().st_size:
        raise ValueError(f"Missing or empty runtime file: {source}")
    check_path(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def deploy_dlls(destination, search, system):
    # Keep Tor's dependencies private. Apps and Qt plugins share the exe directory.
    pending = [file for file in destination.rglob("*")
               if file.suffix.lower() in (".exe", ".dll")]
    seen = set()
    while pending:
        file = pending.pop()
        imports = dependencies(file)
        if file.name == "neroshop.exe" and "qt5quick.dll" not in map(str.lower, imports):
            raise ValueError("Expected a dynamically linked Qt 5 Quick GUI")
        for name in imports:
            check_name(name)
            key = name.lower()
            if not key.endswith(".dll") or key in ("msys-2.0.dll", "cygwin1.dll"):
                raise ValueError(f"Unexpected import in {file}: {name}")
            if key in seen:
                continue
            seen.add(key)
            if key.startswith(("api-ms-win-", "ext-ms-win-")) or (system / key).is_file():
                continue
            for folder in search:
                if (folder / name).is_file():
                    copy(folder / name, destination / name)
                    pending.append(destination / name)
                    break
            else:
                raise ValueError(f"{file} needs {name}, missing from {search}")


def stage(release, bins, plugins, qml, system, work):
    check_path(release)
    app = work / "app"
    for name in ("neroshop.exe", "neroshopd.exe"):
        copy(release / name, app / name)
    copy(ROOT / "LICENSE", app / "LICENSE")
    copy(ROOT / "assets/fonts/FontAwesome/LICENSE.txt", app / "FontAwesome-LICENSE.txt")
    check_path(release / "licenses")
    notices = list((release / "licenses").glob("*.txt"))
    if not notices:
        raise ValueError("Supply redistribution notices in licenses/*.txt")
    for notice in notices:
        copy(notice, app / "licenses" / notice.name)

    # qml.qrc embeds the app, fonts and images. These are its Qt 5 imports.
    for module in MODULES:
        if not (qml / module / "qmldir").is_file():
            raise ValueError(f"Missing Qt 5 QML module: {module}")
    for directory in ("Qt/labs", "QtGraphicalEffects", "QtQml", "QtQuick", "QtQuick.2"):
        shutil.copytree(qml / directory, app / "qml" / directory)
    for plugin in ("platforms/qwindows.dll", "imageformats/qjpeg.dll", "imageformats/qsvg.dll",
                   "imageformats/qgif.dll", "imageformats/qtiff.dll"):
        copy(plugins / plugin, app / "plugins" / plugin)
    # Some libraries are looked up dynamically instead of appearing in import tables.
    for pattern in ("libEGL.dll", "libGLESv2.dll", "opengl32sw.dll",
                    "libssl-*.dll", "libcrypto-*.dll"):
        for library in bins.glob(pattern):
            copy(library, app / library.name)
    (app / "qt.conf").write_text("[Paths]\nPrefix=.\nPlugins=plugins\nQml2Imports=qml\n")
    deploy_dlls(app, (bins, release), system)

    tor = release / "tor"
    check_path(tor)
    copy(tor / "tor.exe", app / "tor/tor.exe")
    deploy_dlls(app / "tor", (tor,), system)

    # Remove exactly the installed files, then remove only empty directories.
    with (work / "remove.nsh").open("w", encoding="ascii") as removal:
        for path in sorted(app.rglob("*"), reverse=True):
            check_name(path.name)
            instruction = "RMDir" if path.is_dir() else "Delete"
            relative = str(path.relative_to(app)).replace("/", "\\")
            print(f'{instruction} "$INSTDIR\\{relative}"', file=removal)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--qmake", default=shutil.which("qmake-qt5") or "qmake")
    parser.add_argument("--makensis", default=shutil.which("makensis") or
                        Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
                        / "NSIS/makensis.exe")
    args = parser.parse_args()
    if os.name != "nt" or os.environ.get("MSYSTEM") != "UCRT64":
        parser.error("Run with native Python in an MSYS2 UCRT64 shell")
    qt = dict(line.split(":", 1) for line in output(args.qmake, "-query").splitlines()
              if ":" in line)
    if not qt["QT_VERSION"].startswith("5.15."):
        parser.error("This package requires Qt 5.15")
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out) as directory:
        work = Path(directory).resolve()
        stage(args.release.absolute(), Path(qt["QT_INSTALL_BINS"]), Path(qt["QT_INSTALL_PLUGINS"]),
              Path(qt["QT_INSTALL_QML"]), Path(os.environ["SystemRoot"]) / "System32", work)
        shutil.copyfile(HERE / "setup.nsi", work / "setup.nsi")
        subprocess.run([args.makensis, "/V2", "setup.nsi"], cwd=work, check=True)
        installer = work / SETUP
        digest = hashlib.sha256(installer.read_bytes()).hexdigest()
        installer.replace(args.out / SETUP)
        (args.out / (SETUP + ".sha256")).write_bytes(f"{digest}  {SETUP}\n".encode("ascii"))
        print(f"Created {args.out / SETUP}")


if __name__ == "__main__":
    main()
