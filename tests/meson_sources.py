"""Check the Meson input lists without a configured build or submodules."""

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def manifest(path):
    text = (ROOT / path).read_text(encoding='utf-8')
    return re.sub(r'#.*', '', re.sub(r"'''.*?'''", '', text, flags=re.S))


APP = manifest('meson.build')
EXTERNAL = manifest('external/meson.build')


def sources(section):
    expanded = re.sub(r"neroshop_(core|gui|daemon|console)_src_dir\s*\+\s*'/",
                      r"'src/\1/", section)
    return set(re.findall(r"'(src/[^']+\.cpp)'", expanded))


class MesonInputs(unittest.TestCase):
    def test_source_paths(self):
        paths = sources(APP)
        self.assertTrue(paths)
        self.assertEqual(sorted(s for s in paths if not (ROOT / s).is_file()), [])

    def test_gui(self):
        # Ignore moc inputs when checking the compilation units.
        targets = sources(APP.split('neroshop_client_srcs =', 1)[1])
        expected = {p.relative_to(ROOT).as_posix() for p in (ROOT / 'src/gui').glob('*.cpp')}
        self.assertEqual({s for s in targets if s.startswith('src/gui/')}, expected)

    def test_moc(self):
        headers = re.search(r'qt5_headers\s*=\s*files\((.*?)\)', APP, re.S)
        expected = {p.relative_to(ROOT).as_posix() for p in (ROOT / 'src/gui').glob('*.hpp')
                    if re.search(r'^\s*Q_OBJECT\b', p.read_text(encoding='utf-8'), re.M)}
        self.assertEqual(set(re.findall(r"'([^']+\.hpp)'", headers.group(1))), expected)
        # Several Q_OBJECT declarations are guarded by NEROSHOP_USE_QT.
        self.assertRegex(APP, r'qt5\.compile_moc\([^)]*extra_args:\s*qt5_args\b')

    def test_monero_cpp(self):
        # The submodule need not be checked out to compare both build lists.
        pattern = r'monero-cpp/src/[\w/]+\.cpp'
        expected = set(re.findall(pattern, manifest('external/CMakeLists.txt')))
        self.assertTrue(expected)
        self.assertEqual(set(re.findall(pattern, EXTERNAL)), expected)

    def test_build_inputs(self):
        for item in ('cpp_std=c++17', 'external/subprocess.h', 'build/pb/message.pb.cc',
                     '-DNEROSHOP_USE_PROTOBUF'):
            with self.subTest(item=item):
                self.assertTrue(item in APP, 'missing ' + item)
        daemon = APP.split('neroshop_daemon_srcs =', 1)[1].split('executable(', 1)[0]
        self.assertIn('src/core/protocol/rpc/protobuf.cpp', sources(daemon))
        self.assertFalse('-li2pd' in APP, 'the external build does not produce i2pd')


if __name__ == '__main__':
    unittest.main()
