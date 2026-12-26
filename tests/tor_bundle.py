"""Offline tests of the Tor build entry point. No third-party tools or sources run."""

import hashlib
import io
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest


BUILD = Path(__file__).resolve().parents[1] / 'contrib' / 'tor' / 'build.sh'
PINS = ['OPENSSL_SHA256', 'LIBEVENT_SHA256', 'ZLIB_SHA256', 'TOR_SHA256']


class TorBundle(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.output = self.root / 'with spaces'
        self.trace = self.root / 'trace'
        self.trace.touch()
        self.env = dict(os.environ, PATH=f'{self.root}:{os.environ["PATH"]}',
                        TRACE=str(self.trace), TMPDIR=str(self.root))
        self.stub('uname', 'case "$1" in -s) echo Linux;; -m) echo x86_64;; esac')
        copyright = self.root / 'musl copyright'
        copyright.write_text('musl notice')
        self.env['MUSL_COPYRIGHT'] = str(copyright)
        self.stub('curl', """
echo "$*" >> "$TRACE"
while [ "$#" -gt 0 ]; do
    if [ "$1" = --output ]; then
        file=${3##*/}
        cp "$TMPDIR/${file%%-*}.tar.gz" "$2"
        exit
    fi
    shift
done
exit 1
""")
        self.stub('make', """
name=${PWD##*/}
test "$CC" = musl-gcc
test -e configured
case "$name $*" in
    tor*"src/app/tor")
        mkdir -p src/app
        echo fixture > src/app/tor
        ;;
    *install*)
        test -e built
        for arg in "$@"; do
            case "$arg" in DESTDIR=*) dest=${arg#*=};; esac
        done
        mkdir -p "$dest/usr/lib"
        case "$name" in
            openssl) libs="ssl crypto";;
            libevent) libs=event;;
            zlib) libs=z;;
            *) exit 3;;
        esac
        for lib in $libs; do
            if [ "$lib" != "${OMIT:-}" ]; then echo "$lib" > "$dest/usr/lib/lib$lib.a"; fi
        done
        ;;
    *) touch built;;
esac
""")
        self.stub('readelf', """
test -f "$5"
echo '  Machine:                           Advanced Micro Devices X86-64'
echo '  Class:                             ELF64'
echo "  Type:                              ${ELF_TYPE:-EXEC}"
echo "${EXTRA_ELF:-}"
""")
        for pin in PINS:
            name = pin.split('_')[0].lower()
            archive = self.root / f'{name}.tar.gz'
            config = 'Configure' if name == 'openssl' else 'configure'
            notice = 'LICENSE.txt' if name == 'openssl' else 'LICENSE'
            script = b'''#!/bin/sh
set -eu
echo "${PWD##*/} $CC $* ${CPPFLAGS:-} ${LDFLAGS:-}" >> "$TRACE"
touch configured
'''
            with tarfile.open(archive, 'w:gz') as files:
                for item, content in [(config, script), (notice, name.encode())]:
                    member = tarfile.TarInfo(f'fixture/{item}')
                    member.mode = 0o755
                    member.size = len(content)
                    files.addfile(member, io.BytesIO(content))
            self.env[pin] = hashlib.sha256(archive.read_bytes()).hexdigest()

    def stub(self, name, script):
        path = self.root / name
        path.write_text('#!/bin/sh\nset -eu\n' + script + '\n')
        path.chmod(0o755)

    def build(self, expected_error=None):
        result = subprocess.run(['bash', str(BUILD), str(self.output)], env=self.env,
                                capture_output=True, text=True, timeout=10)
        if expected_error:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(expected_error, result.stderr)
            self.assertFalse((self.output / 'tor').exists())
        else:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return self.trace.read_text()

    def test_bad_pin_stops_before_download(self):
        for pin in PINS:
            valid = self.env[pin]
            for bad in ('', 'g' * 64):
                self.env[pin] = bad
                self.assertEqual(self.build(pin), '')
            self.env[pin] = valid

    def test_recorded_pins_are_used_when_the_environment_has_none(self):
        recorded = dict(line.split('=', 1) for line in
                        (BUILD.parent / 'pins.env').read_text().splitlines()
                        if line and not line.startswith('#'))
        self.assertEqual(sorted(recorded), sorted(PINS))
        for pin in PINS:
            self.assertRegex(recorded[pin], '^[0-9a-f]{64}$')
            del self.env[pin]
        # The synthetic archives cannot match the digests of the real releases.
        self.assertIn('openssl', self.build('SHA-256 mismatch'))

    def test_missing_musl_notice_skips_download(self):
        Path(self.env['MUSL_COPYRIGHT']).unlink()
        self.assertEqual(self.build('MUSL_COPYRIGHT'), '')

    def test_wrong_architecture_skips_download(self):
        self.stub('uname', 'case "$1" in -s) echo Linux;; -m) echo aarch64;; esac')
        self.assertEqual(self.build('x86_64 Linux'), '')

    def test_bad_last_archive_prevents_any_extraction(self):
        self.env['TOR_SHA256'] = '0' * 64
        self.stub('tar', 'echo extracted >> "$TRACE"; exit 1')
        self.assertNotIn('extracted', self.build('SHA-256 mismatch'))

    def test_dynamic_executable_is_never_staged(self):
        for marker in ['INTERP', '(NEEDED)']:
            self.env['EXTRA_ELF'] = marker
            self.build('static')

    def test_non_executable_is_never_staged(self):
        self.env['ELF_TYPE'] = 'REL'
        self.build('static')

    def test_missing_archive_stops_before_tor(self):
        self.env['OMIT'] = 'ssl'
        self.assertNotIn('tor musl-gcc', self.build('libssl.a'))

    def test_source_build_and_stage(self):
        log = self.build()
        self.assertEqual(log.count('https://'), 4)
        self.assertEqual(log.count('--proto =https'), 4)
        # What a musl-gcc build of OpenSSL cannot compile.
        for flag in ('no-secure-memory', 'no-afalgeng', 'no-async'):
            self.assertIn(' ' + flag, log)
        for flag in ('no-shared', '--disable-shared', '--static', '--enable-static-tor'):
            self.assertIn(flag, log)
        for name in ('openssl', 'libevent', 'zlib', 'tor'):
            config, = [line for line in log.splitlines() if line.startswith(name + ' ')]
            self.assertIn(' musl-gcc ', config)
            self.assertIn('--prefix=/usr ', config)
            if name == 'tor':
                self.assertIn('--sysconfdir=/etc ', config)
                self.assertIn('--localstatedir=/var ', config)
                self.assertIn(' -static', config)
                for dep in ('openssl', 'libevent', 'zlib'):
                    self.assertIn('--enable-static-' + dep, config)
                    self.assertIn('--with-' + dep + '-dir=', config)
        self.assertEqual((self.output / 'licenses/musl').read_text(), 'musl notice')
        self.assertTrue(os.access(self.output / 'tor', os.X_OK))
        sources = (self.output / 'sources.sha256').read_text().splitlines()
        self.assertEqual(len(sources), 4)
        for pin, source in zip(PINS, sources):
            self.assertTrue(source.startswith(self.env[pin] + '  https://'))
            self.assertTrue((self.output / 'licenses' / pin.split('_')[0].lower()).is_file())


if __name__ == '__main__':
    unittest.main()
