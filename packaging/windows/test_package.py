"""Run with python -B packaging/windows/test_package.py. No Qt or Windows needed."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import package


class PackageTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.release = self.root / "Release files"
        self.qt = self.root / "Qt"
        self.system = self.root / "System32"
        self.stage = self.root / "staging"
        self.stage.mkdir()
        for file in ("neroshop.exe", "neroshopd.exe", "libextra.dll", "unused.dll",
                     "tor/tor.exe", "tor/libextra.dll", "licenses/notices.txt",
                     "keys/private.pem", "tor/data/state"):
            self.write(self.release / file)
        self.write(self.system / "kernel32.dll")
        for file in ("bin/Qt5Core.dll", "bin/Qt5Quick.dll", "bin/libgcc.dll",
                     "plugins/platforms/qwindows.dll", "plugins/imageformats/qjpeg.dll",
                     "plugins/imageformats/qsvg.dll", "plugins/imageformats/qgif.dll",
                     "plugins/imageformats/qtiff.dll", "bin/libplugin.dll"):
            self.write(self.qt / file)
        for module in package.MODULES:
            self.write(self.qt / "qml" / module / "qmldir")
            self.write(self.qt / "qml" / module / "plugin.dll")
        self.write(self.qt / "qml/QtQuick/Controls.2/icon@2x.png")
        self.imports = {
            "neroshop.exe": ["Qt5Quick.dll"],
            "qt5quick.dll": ["Qt5Core.dll"],
            "qt5core.dll": ["KERNEL32.DLL", "libgcc.dll"],
            "libgcc.dll": ["Qt5Core.dll"],
            "neroshopd.exe": ["libextra.dll"],
            "tor.exe": ["libextra.dll"],
            "plugin.dll": ["libplugin.dll"],
        }

    def write(self, file):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(str(file))

    def assemble(self):
        with patch.object(package, "dependencies",
                          side_effect=lambda file: self.imports.get(file.name.lower(), [])):
            package.stage(self.release, self.qt / "bin", self.qt / "plugins",
                          self.qt / "qml", self.system, self.stage)

    def test_assembles_just_runtime_files(self):
        self.assemble()
        app = self.stage / "app"
        for file in ("neroshop.exe", "neroshopd.exe", "tor/tor.exe", "libgcc.dll",
                     "Qt5Core.dll", "plugins/platforms/qwindows.dll", "qt.conf", "libplugin.dll",
                     "plugins/imageformats/qtiff.dll", "qml/QtQuick/Controls.2/icon@2x.png",
                     "qml/QtQuick/Controls.2/qmldir", "licenses/notices.txt", "LICENSE"):
            self.assertTrue((app / file).is_file(), file)
        for file in ("tor/libextra.dll", "libextra.dll"):
            self.assertEqual((app / file).read_text(), (self.release / file).read_text())
        for file in ("unused.dll", "kernel32.dll", "keys/private.pem", "tor/data/state"):
            self.assertFalse((app / file).exists(), file)
        removal = (self.stage / "remove.nsh").read_text()
        self.assertIn(r'Delete "$INSTDIR\tor\tor.exe"', removal)
        self.assertLess(removal.index(r'Delete "$INSTDIR\tor\tor.exe"'),
                        removal.index(r'RMDir "$INSTDIR\tor"'))
        self.assertNotIn("RMDir /r", removal)
        self.assertNotIn("*", removal)

    def test_rejects_wrong_qt_gui(self):
        self.imports["neroshop.exe"] = ["Qt6Quick.dll"]
        with self.assertRaisesRegex(ValueError, "Qt 5"):
            self.assemble()

    def test_msys_runtime_is_fatal(self):
        self.imports["neroshopd.exe"] = ["msys-2.0.dll"]
        with self.assertRaisesRegex(ValueError, "msys-2.0"):
            self.assemble()

    def test_tor_cannot_borrow_application_dlls(self):
        (self.release / "tor/libextra.dll").unlink()
        with self.assertRaisesRegex(ValueError, "libextra.dll"):
            self.assemble()

    def test_missing_dependency_is_fatal(self):
        self.imports["libgcc.dll"] = ["missing.dll"]
        with self.assertRaisesRegex(ValueError, "missing.dll"):
            self.assemble()

    def test_missing_tor_is_fatal(self):
        (self.release / "tor/tor.exe").unlink()
        with self.assertRaisesRegex(ValueError, "tor.exe"):
            self.assemble()

    def test_missing_qml_module_is_fatal(self):
        (self.qt / "qml/QtQuick/Controls.2/qmldir").unlink()
        with self.assertRaisesRegex(ValueError, "Controls.2"):
            self.assemble()

    def test_rejects_paths_in_imports(self):
        self.imports["neroshopd.exe"] = ["../bad.dll"]
        with self.assertRaisesRegex(ValueError, "bad.dll"):
            self.assemble()

    def test_rejects_nsis_metacharacters(self):
        self.write(self.release / "licenses" / "$INSTDIR.txt")
        with self.assertRaisesRegex(ValueError, "INSTDIR"):
            self.assemble()

    def test_pe_architecture_and_imports(self):
        with patch.object(package, "output", return_value="file format pei-i386"):
            with self.assertRaisesRegex(ValueError, "x86-64"):
                package.dependencies(self.release / "neroshop.exe")
        with patch.object(package, "output", return_value=(
                "foo.exe: file format pei-x86-64\n\tDLL Name: Qt5Quick.dll\n")):
            self.assertEqual(package.dependencies(self.release / "neroshop.exe"), ["Qt5Quick.dll"])


if __name__ == "__main__":
    unittest.main()
