#pragma once

#include <QObject>
#include <QStringList>
#include <QTranslator>

namespace neroshop {

class LanguageManager final : public QObject {
    Q_OBJECT
    Q_PROPERTY(QStringList names READ names CONSTANT)
    Q_PROPERTY(QString code READ code NOTIFY languageChanged)
    Q_PROPERTY(int currentIndex READ currentIndex NOTIFY languageChanged)

public:
    explicit LanguageManager(const QString &preferred);

    QStringList names() const;
    QString code() const;
    int currentIndex() const { return current_; }
    Q_INVOKABLE void select(int index);

signals:
    void languageChanged();

private:
    int current_ = 0;
    QTranslator translator_;
};

} // namespace neroshop
