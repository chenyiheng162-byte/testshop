#!/usr/bin/env python3
"""build.py <repo> <workdir> [--qt] [--sanitize=thread]  Compiles the real wallet_manager.{cpp,hpp} against a fake wallet."""
import pathlib, shutil, subprocess, sys
repo, work = (pathlib.Path(a).resolve() for a in sys.argv[1:3]); opts = sys.argv[3:]
here = pathlib.Path(__file__).resolve().parent
shutil.rmtree(work, ignore_errors=True); shutil.copytree(here / "fake", work)
for f in ("wallet_manager.cpp", "wallet_manager.hpp"): shutil.copy(repo / "src/gui" / f, work / "gui" / f)
files = [here / "test.cpp", work / "gui/wallet_manager.cpp"]
flags = ["-std=c++17", "-O1", "-g", "-Wall", "-Wno-unused", "-DNEROSHOP_USE_QT", "-I", str(work), "-pthread"] + ["-f" + o[2:].replace("sanitize", "sanitize") for o in opts if o.startswith("--sanitize")]
if "--qt" in opts:
    subprocess.check_call(["/usr/lib/qt5/bin/moc", "-DNEROSHOP_USE_QT", str(work / "gui/wallet_manager.hpp"), "-o", str(work / "moc.cpp")]); files.append(work / "moc.cpp")
    flags += ["-DREAL_QT", "-fPIC"] + subprocess.check_output(["pkg-config", "--cflags", "--libs", "Qt5Core"], text=True).split()
else: flags += ["-I", str(here / "qt")]
sys.exit(subprocess.call(["c++", *map(str, files), *flags, "-o", str(work / "test")]))
