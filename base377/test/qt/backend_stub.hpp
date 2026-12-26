#pragma once
#include "enum_wrapper.hpp"
#include <QVariantMap>
namespace neroshop { struct Backend { static bool hasNsfwTag(const QVariantMap&); static bool isIllicitItem(const QVariantMap&); }; }
