#pragma once

#include "../core/market/image.hpp"

#include <nlohmann/json_fwd.hpp>
#include <QVariant>

namespace neroshop::images {

// Build a draft without sharing anything. Only submitted() may publish it.
QVariantMap imageObject(const QString& path, int id);
Image submitted(const QVariantMap& draft, bool connected);
bool saveLocal(const QString& path, const QString& key, const QString& folder);

QVariantList productImages(const QString& key, const nlohmann::json& records);
QVariantMap avatarImage(const std::string& key, const nlohmann::json& record);

} // namespace neroshop::images
