#include "language_manager.hpp"

#include <QCoreApplication>
#include <QDebug>

namespace neroshop {
namespace {

struct Language {
    QString code;
    QString name;
};

// Show endonyms so the selector stays readable after switching languages.
// Only these catalog names may be loaded, regardless of the settings value.
const QList<Language> languages = {
    {QStringLiteral("en"), QStringLiteral("English")},
    {QStringLiteral("zh_CN"), QStringLiteral("简体中文")},
    {QStringLiteral("ja_JP"), QStringLiteral("日本語")},
};

} // namespace

LanguageManager::LanguageManager(const QString &preferred)
{
    // Unknown settings, including the old "English" label, use source text.
    for (int i = 1; i < languages.size(); ++i) {
        if (preferred == languages.at(i).code) {
            select(i);
            break;
        }
    }
}

QStringList LanguageManager::names() const
{
    QStringList names;
    for (const auto &language : languages)
        names.append(language.name);
    return names;
}

QString LanguageManager::code() const
{
    return languages.at(current_).code;
}

void LanguageManager::select(int index)
{
    if (index < 0 || index >= languages.size() || index == current_)
        return;

    if (current_ != 0)
        QCoreApplication::removeTranslator(&translator_);
    current_ = 0;
    if (index != 0) {
        const auto file = QStringLiteral(":/i18n/neroshop_%1.qm").arg(languages.at(index).code);
        if (translator_.load(file) && QCoreApplication::installTranslator(&translator_))
            current_ = index;
        else
            qWarning() << "Could not load" << file << "using English";
    }
    emit languageChanged();
}

} // namespace neroshop
