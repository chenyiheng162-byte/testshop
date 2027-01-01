"""Run the photo worker checks without Qt, protobuf or a real daemon."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'src/gui/value_loader.cpp').read_text()
source = '\n'.join(line for line in source.splitlines() if not line.startswith('#include "../core/'))
cases = [
    ('offline', 'if (!sent && !image)', 'if (!sent)', 'miss.load()'),
    ('local', 'local && result != Result::Found && !(image', 'local && !(image', 'remoteLocal == 0'),
    ('priority', 'if (pending.count(key)) schedule(key, false);', '', 'delivered == 2'),
    ('status', 'else if (!local && !maxValues && data_map.count("image_status"))', 'else if (false)', 'classified.load()'),
    ('reopen', 'item.background = state.background; // Reopened as a page during shutdown', '', 'delivered == 3'),
    ('cancel', 'active->second->shutdown();', '', 'interrupted == workers - 1'),
]
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder)

    def run(program):
        (path / 'value_loader.inc').write_text(program)
        subprocess.run([os.getenv('CXX', 'c++'), '-std=c++17', '-pthread', '-I', root / 'src',
                        '-I', root / 'src/gui', '-I', path, root / 'tests/images/card_queue.cpp',
                        '-o', path / 'queue-test'], check=True)
        return subprocess.run([path / 'queue-test'], capture_output=True, text=True, timeout=12)

    result = run(source)
    if result.returncode:
        sys.exit(result.stderr or 'queue test crashed')
    print(result.stdout.strip())
    if '--negative' in sys.argv:
        for case, old, new, expected in cases:
            if source.count(old) != 1:
                sys.exit('update mutation: ' + case)
            result = run(source.replace(old, new))
            if result.returncode != 1 or 'FAIL ' not in result.stderr or expected not in result.stderr:
                sys.exit(f'{case}: unexpected result {result.returncode} {result.stderr}')
            print(case, 'rejected:', result.stderr.strip())
