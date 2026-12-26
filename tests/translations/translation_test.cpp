// A small Qt-only test. No wallet, daemon, GUI platform or user settings required.
#include "language_manager.hpp"

#include <QCoreApplication>
#include <QDebug>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QResource>
#include <QUrl>
#include <memory>

using neroshop::LanguageManager;

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    {
        LanguageManager languages(QStringLiteral("English")); // legacy setting
        QQmlEngine engine;
        QObject::connect(&languages, &LanguageManager::languageChanged,
                         &engine, &QQmlEngine::retranslate);
        QQmlComponent component(&engine);
        component.setData(R"(
            import QtQml 2.12
            QtObject {
                readonly property string label: qsTr("Language:")
                readonly property string missing: qsTr("English fallback")
                readonly property string key: "None"
                readonly property var options: ({"None": qsTr("None")})
                readonly property string displayed: options[key]
            }
        )", QUrl(QStringLiteral("qrc:/qml/components/SettingsDialog.qml")));
        std::unique_ptr<QObject> view(component.create());
        if (!view) {
            qCritical() << component.errors();
            return 1;
        }

        auto label = [&] { return view->property("label").toString(); };
        auto verifyOption = [&] {
            const auto expected = QCoreApplication::translate("SettingsDialog", "None");
            if (view->property("key").toString() != "None" ||
                view->property("displayed").toString() != expected)
                qFatal("Expected a localized label and stable option key");
        };
        const QString english = QStringLiteral("Language:");
        if (languages.code() != "en" || label() != english)
            qFatal("Expected English at startup");

        languages.select(1);
        verifyOption();
        const auto chinese = label();
        if (languages.code() != "zh_CN" || chinese.isEmpty() || chinese == english)
            qFatal("Could not switch to Simplified Chinese");
        if (view->property("missing").toString() != "English fallback")
            qFatal("Missing message must retain the source text");

        if (QCoreApplication::translate("Gui", "Connected") == "Connected")
            qFatal("Missing C++ translation");

        languages.select(2);
        verifyOption();
        if (languages.code() != "ja_JP" || label().isEmpty() ||
            label() == english || label() == chinese)
            qFatal("Could not switch to Japanese");
        languages.select(-1);
        languages.select(languages.names().size());
        if (languages.code() != "ja_JP")
            qFatal("Invalid indices should not change the selection");

        languages.select(0);
        verifyOption();
        if (languages.code() != "en" || label() != english)
            qFatal("Old translator still installed");
    }

    {
        LanguageManager restored(QStringLiteral("ja_JP"));
        if (restored.code() != "ja_JP" ||
            QCoreApplication::translate("SettingsDialog", "Language:") == "Language:")
            qFatal("Failed to restore the selected language");
    }
    LanguageManager unknown(QStringLiteral("../../untrusted"));
    if (unknown.code() != "en")
        qFatal("Unknown language must fall back to English");

    Q_CLEANUP_RESOURCE(neroshop_languages);
    LanguageManager unavailable(QStringLiteral("zh_CN"));
    if (unavailable.code() != "en")
        qFatal("Missing catalog must fall back to English");
}
