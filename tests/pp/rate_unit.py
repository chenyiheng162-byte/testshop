"""rate_unit.py COMMIT: builds that commit's currency_rate_provider with tests/pp/rate_unit.cpp and runs it."""
import pathlib, shlex, subprocess as sp, sys, tempfile
root = pathlib.Path(__file__).resolve().parents[2]; ref = sys.argv[1]
def show(path): return sp.check_output(['git', '-C', str(root), 'show', f'{ref}:{path}'], text=True)
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); gui = d / 'gui'; api = d / 'core/price_api'; gui.mkdir(); api.mkdir(parents=True)
    for f in ('currency_map.hpp', 'currency_enum.hpp'): (api / f).write_text(show('src/core/price_api/' + f))
    (api / 'currency_converter.hpp').write_text('#pragma once\n#include "currency_enum.hpp"\nnamespace neroshop { struct Converter { static double get_price(Currency, Currency); }; }\n')
    (gui / 'settings_manager.hpp').write_text('#pragma once\n#include <QObject>\nnamespace neroshop { class SettingsManager : public QObject { Q_OBJECT\npublic: static SettingsManager& instance() { static SettingsManager s; return s; }\nsignals: void priceSourceChanged(); }; }\n')
    (gui / 'currency_rate_provider.hpp').write_text(show('src/gui/currency_rate_provider.hpp'))
    cpp = show('src/gui/currency_rate_provider.cpp').replace('QDateTime::currentMSecsSinceEpoch()', 'fakeNow()')
    (gui / 'currency_rate_provider.cpp').write_text('#include <qglobal.h>\nqint64 fakeNow();\n' + cpp)
    for h in ('currency_rate_provider', 'settings_manager'):
        sp.run(['/usr/lib/qt5/bin/moc', gui / f'{h}.hpp', '-o', gui / f'moc_{h}.cpp'], check=True)
    flags = shlex.split(sp.check_output(['pkg-config', '--cflags', '--libs', 'Qt5Core', 'Qt5Qml', 'Qt5Concurrent'], text=True))
    sp.run(['g++', '-std=c++17', '-fPIC', f'-I{gui}', gui / 'currency_rate_provider.cpp', gui / 'moc_currency_rate_provider.cpp',
            gui / 'moc_settings_manager.cpp', root / 'tests/pp/rate_unit.cpp', '-o', d / 'check'] + flags, check=True)
    sys.exit(sp.run([d / 'check'], timeout=120).returncode)
