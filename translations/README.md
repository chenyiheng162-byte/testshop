# Translating the interface

Select **Settings → Localization → Language** to switch between English,
简体中文 and 日本語. This changes the interface independently of the wallet
seed language. A message already shown by a one-time notification keeps its
original text. QML bindings update immediately and the choice is restored
from the application's settings on startup.

English source text is the fallback for an unknown language, a missing
catalog or a missing message. The Qt 5 GUI build runs `lrelease` and embeds
the resulting `.qm` files under `:/i18n`. Only the editable `.ts` catalogs
belong in Git. Install the Qt 5 Linguist tools, including their CMake files
(`qttools5-dev` and `qttools5-dev-tools` on Debian/Ubuntu).

## Adding a language

From the repository root, use French as an example.

1. Create the catalog with the Qt 5 version of `lupdate`.

   ```sh
   lupdate qml src/gui -locations none -source-language en -target-language fr_FR -ts translations/neroshop_fr_FR.ts
   ```

2. Open the file in Qt Linguist. Translate every entry and mark it finished.
   Keep all placeholders such as `%1` and `%2`, along with any necessary
   line breaks. Check the context when two controls use the same English word.
3. Append the locale code and native name (`fr_FR`, `Français`) to
   `languages` in `src/gui/language_manager.cpp`. Add `neroshop_fr_FR.ts` to
   `catalogs` in `translations/CMakeLists.txt` and put
   `<file>neroshop_fr_FR.qm</file>` in `translations/neroshop_languages.qrc`.
   Meson uses the same resource list.
4. Rebuild and test the new language, then switch back to English.
   Restart once to check that the selection persists.

Use a literal `qsTr("...")` in QML or
`QCoreApplication::translate("Gui", "...")` in C++. Translate complete
phrases with placeholders. Keep addresses, user content, model keys,
configuration values and filenames independent of the displayed labels.
After editing the English source run `cmake --build build --target update_translations`
and review the changes in Qt Linguist. The normal build leaves the source
catalogs untouched.

## Checks

The first command is an offline check for the project's literal calls, obvious
unwrapped labels, missing or duplicate messages, resources, placeholders,
marketplace keys and ambiguous location names.
The second runs Qt's own extractor into a temporary file and compares that
list against every catalog. Use Qt's result for the definitive list, including
any future `QObject::tr` calls.

```sh
python3 tests/check_translations.py
python3 tests/check_translations.py --lupdate lupdate
```

The standalone Qt 5.15 test uses a QML binding and the same embedded catalogs
as the application. It checks startup, language changes and fallback without
a display server, wallet or daemon.

```sh
cmake -S tests/translations -B build/translations-test
cmake --build build/translations-test
(cd build/translations-test && ctest --output-on-failure)
```

For a GUI smoke test, change languages with a tab selected and a product
draft open. Verify that the selection, entered data, location, delivery and
payment choices stay intact. Check that the wallet seed language, currency,
theme and proxy stay unchanged after a restart. Verify that cancel buttons
still cancel after switching languages. Use a disposable profile and avoid
sending any payments.
