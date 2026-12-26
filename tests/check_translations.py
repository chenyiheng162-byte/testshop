"""Check the shipped catalogs offline, optionally using Qt's own extractor."""

import argparse
import ast
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

# Handle quoted strings before comment markers to preserve URLs. This quick
# check covers the literal calls in this project. Use --lupdate for Qt's parser.
STRING = r'''(?:"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')'''
COMMENTS = re.compile(rf'(?<!\\)//[^\n]*|/\*[\s\S]*?\*/|{STRING}')
CALL = re.compile(
    rf'\b(?:qsTr\s*\(|QCoreApplication::translate\s*\(\s*({STRING})\s*,)'
    rf'\s*({STRING})\s*\)'
)
LABEL = re.compile(
    rf'(?:\b(?:text|title|placeholderText|displayText)\s*:|\b\w+\.text\s*=(?!=)|'
    rf'\b(?:showNotification|showToast)\(|\bnameFilters\s*:\s*\[)\s*({STRING})'
)


def sources(base):
    messages = set()
    paths = list((base / 'qml').rglob('*.qml')) + list((base / 'src/gui').glob('*.cpp'))
    for path in paths:
        code = COMMENTS.sub(lambda m: '\n' * m[0].count('\n') if m[0].startswith('/')
                            else m[0], path.read_text(encoding='utf-8'))
        for context, source in CALL.findall(code):
            messages.add((ast.literal_eval(context) if context else path.stem,
                          ast.literal_eval(source)))
        if path.suffix != '.qml':
            continue
        for line_no, line in enumerate(code.splitlines(), 1):
            for match in re.finditer(r'\bqsTr\s*\(', line):
                if not CALL.match(line, match.start()):
                    raise ValueError(f'{path}:{line_no}: use a literal qsTr argument')
            for literal in LABEL.findall(line):
                text = ast.literal_eval(literal)
                if re.search('[A-Za-z]', text) and text not in ('XMR', 'monerod', 'x'):
                    raise ValueError(f'{path}:{line_no}: untranslated label {text!r}')
    if not messages:
        raise ValueError('no translatable source strings found')
    return messages


def qt_sources(base, lupdate):
    with tempfile.TemporaryDirectory() as directory:
        ts = Path(directory) / 'sources.ts'
        subprocess.run([lupdate, 'qml', 'src/gui', '-locations', 'none', '-ts', str(ts)],
                       cwd=base, check=True)
        return {(ctx.findtext('name'), msg.findtext('source'))
                for ctx in ET.parse(ts).findall('context') for msg in ctx.findall('message')}


def market_locations(base):
    # The editor can accept a backend key or its translated location label.
    qml = (base / 'qml/components/MarketLabels.qml').read_text(encoding='utf-8')
    labels = dict(re.findall(r'"([^"]+)":\s*qsTr\("([^"]+)"\)', qml))
    market = base / 'src/core/market'
    categories = re.findall(r'^\s*\{\s*\d+,\s*"([^"]+)"',
                            (market / 'category.hpp').read_text(encoding='utf-8'), re.M)
    locations = re.findall(r'^    \{"([^"]+)"',
                           (market / 'location.hpp').read_text(encoding='utf-8'), re.M)
    if not categories or not locations:
        raise ValueError('Could not read the marketplace keys')
    for key in categories + locations:
        if labels.get(key) != key:
            raise ValueError(f'Missing or mismatched market label for {key}')
    print(f'{len(categories)} category keys, {len(locations)} location keys')
    return set(locations)


def check(path, expected, locations=()):
    ts = ET.parse(path).getroot()
    if 'neroshop_' + ts.get('language', '') != path.stem:
        raise ValueError(f'{path}: language does not match filename')
    actual = set()
    location_inputs = {key: key for key in locations}
    for ctx in ts.findall('context'):
        for message in ctx.findall('message'):
            source = message.findtext('source')
            key = ctx.findtext('name'), source
            translation = message.find('translation')
            if key in actual:
                raise ValueError(f'{path}: duplicate {key}')
            if (translation is None or translation.get('type') or
                    not (translation.text or '').strip()):
                raise ValueError(f'{path}: missing translation for {key}')
            if sorted(re.findall(r'%L?\d+|%n', source)) != sorted(
                    re.findall(r'%L?\d+|%n', translation.text)):
                raise ValueError(f'{path}: placeholder mismatch for {key}')
            if key[0] == 'MarketLabels' and source in locations:
                if location_inputs.setdefault(translation.text, source) != source:
                    raise ValueError(f'{path}: ambiguous location {translation.text!r}')
            actual.add(key)
    if expected != actual:
        raise ValueError(f'{path}: missing {sorted(expected - actual)}, '
                         f'obsolete {sorted(actual - expected)}')
    print(f'{path}: {len(actual)} messages')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lupdate', help='path to Qt 5 lupdate')
    args = parser.parse_args()
    base = Path(__file__).resolve().parents[1]
    expected = qt_sources(base, args.lupdate) if args.lupdate else sources(base)
    catalogs = base / 'translations'
    files = sorted(catalogs.glob('neroshop_*.ts'))
    qrc = ET.parse(catalogs / 'neroshop_languages.qrc')
    resources = {item.text for item in qrc.findall('qresource[@prefix="/i18n"]/file')}
    if (resources != {path.with_suffix('.qm').name for path in files} or
            not {'neroshop_zh_CN.qm', 'neroshop_ja_JP.qm'} <= resources):
        raise ValueError('Catalogs and Qt resources do not match')
    locations = market_locations(base)
    for path in files:
        check(path, expected, locations)
