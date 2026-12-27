#include "user_manager.hpp"

#include <QDateTime>

#include "../core/market/cart.hpp"
#include "../core/market/category.hpp"
#include "../core/database/database.hpp"
#include "../core/protocol/transport/client.hpp"
#include "../core/tools/logger.hpp"
#include "enum_wrapper.hpp"
#include "../core/protocol/rpc/protobuf.hpp"
#include "listings_model.hpp"
#include "backend.hpp"
#include "../core/market/inventory_edit.hpp"
#include "../core/market/listing.hpp"
#include "../core/tools/timestamp.hpp"
#include "../core/tools/uuid.hpp"
#include <QFileInfo>
#include <QImageReader>
#include <QCoreApplication>
#include <QPointer>
#include "../core/market/seller_rating.hpp"
#include "../core/market/submission.hpp"

neroshop::UserManager::UserManager(QObject *parent) : QObject(parent)
{
    connect(this, &UserManager::userChanged, this, [this] {
        ++submissionSession;
        *submissionCancelled = true;
        submissionCancelled = std::make_shared<std::atomic_bool>(false);
        emit submissionsChanged();
    });
    connect(QCoreApplication::instance(), &QCoreApplication::aboutToQuit, this, [this] {
        *submissionCancelled = true;
    });
}

neroshop::UserManager::~UserManager() {
    *submissionCancelled = true;
#ifdef NEROSHOP_DEBUG
    std::cout << "user manager deleted\n";
#endif
}
//----------------------------------------------------------------
// Reopening a page (or signing in again) must not resend an in-flight
// write. A different account can start its own operation immediately.
bool neroshop::UserManager::isSubmitting(Submit kind) const {
    if (!_user) return false;
    for (const auto& [key, owner] : submissions) {
        if (key.first == kind && owner == _user->get_id()) return true;
    }
    return false;
}

bool neroshop::UserManager::beginSubmit(Submit kind) {
    if (!_user || *submissionCancelled || isSubmitting(kind)) return false;
    QPointer<UserManager> self(this);
    const auto session = submissionSession;
    submissions.emplace(std::make_pair(kind, session), _user->get_id());
    emit submissionsChanged();
    if (!self) return false;
    if (session == submissionSession) return true;
    finishSubmit(kind, session);
    return false;
}

void neroshop::UserManager::finishSubmit(Submit kind, quint64 session) {
    submissions.erase({kind, session});
    emit submissionsChanged();
}

bool neroshop::UserManager::needsCheck(Submit kind) const {
    return _user && unconfirmed.count({kind, _user->get_id()});
}

// A check only reads the original record. It never signs or sends another one.
void neroshop::UserManager::checkSubmit(Submit kind) {
    if (!needsCheck(kind) || !beginSubmit(kind)) return;
    const auto session = submissionSession;
    try {
        const auto write = unconfirmed.at({kind, _user->get_id()});
        ListingsLoader::instance()->submit([write, cancelled = submissionCancelled](Client *client) {
            return client && !*cancelled && write->check(*client);
        }, this, [this, write, session, kind](bool ok) {
            completeWrite(kind, session, write, ok);
        });
    } catch (...) {
        finishSubmit(kind, session);
    }
}

void neroshop::UserManager::completeWrite(Submit kind, quint64 session,
                                           const std::shared_ptr<PendingWrite>& write, bool ok, int imageError) {
    const auto key = std::make_pair(kind, submissions.at({kind, session}));
    if (!ok && write->sent()) unconfirmed[key] = write;
    else unconfirmed.erase(key);

    QPointer<UserManager> self(this);
    if (_user && session == submissionSession) {
        if (kind == Submit::Message) emit messageSubmitted(ok);
        if (kind == Submit::Listing) {
            emit listingSubmitted(ok, imageError);
            if (self && ok && session == submissionSession) emit productsCountChanged();
            if (self && ok && session == submissionSession) emit inventoryChanged();
        }
    }
    if (self) finishSubmit(kind, session);
}

namespace neroshop {

// The worker owns the signed listing. No QML objects, wallet or seller here.
static bool publishListing(Client& client, Listing& listing, const QStringList& files,
                           int& imageError, const std::atomic_bool& cancelled, PendingWrite& write) {
    for (int i = 0; i < files.size(); ++i) {
        if (cancelled) return false;
        if (files[i].isEmpty()) continue;
        QImageReader reader(files[i]);
        const auto size = reader.size();
        if (!size.isValid() || !Backend::isSupportedImageDimension(size.width(), size.height())) {
            imageError = 1;
            return false;
        }
        if (QFileInfo(files[i]).size() > NEROSHOP_MAX_IMAGE_SIZE) {
            imageError = 2;
            return false;
        }
        const auto map = Backend::uploadImageToObject(files[i], i);
        if (map.isEmpty()) return false;
        Image image{};
        image.name = map.value("name").toString().toStdString();
        image.id = i;
        image.source = files[i].toStdString();
        image.size = map.value("size").toUInt();
        image.piece_size = map.value("piece_size").toUInt();
        image.width = map.value("width").toUInt();
        image.height = map.value("height").toUInt();
        if (!image.width || !image.height || !Backend::isSupportedImageDimension(image.width, image.height)) {
            imageError = 1;
            return false;
        }
        if (image.size > NEROSHOP_MAX_IMAGE_SIZE) {
            imageError = 2;
            return false;
        }
        const auto hashes = map.value("pieces").toStringList();
        for (const auto& hash : hashes) image.pieces.push_back(hash.toStdString());
        const auto bytes = map.value("data").toByteArray();
        image.data.assign(bytes.begin(), bytes.end());
        listing.get_product()->add_image(image);
    }
    const auto images = listing.get_product()->get_images();
    if (images.empty() || cancelled) return false;
    const bool ok = !Seller::publish_listing(client, listing, &write).empty();
    if (!write.sent()) return false;
    // The daemon may have kept a listing even if its reply was lost.
    const auto key = QString::fromStdString(write.key());

    // An image cache failure after acknowledgement must not invite a repeat PUT.
    try {
        Backend::saveProductThumbnail(images.front(), key);
        for (const auto& image : images) Backend::saveProductImage(image, key);
    } catch (...) {
        log_error("Could not save listing images");
    }
    return ok;
}

} // namespace neroshop

bool neroshop::UserManager::listProduct(
    const QString& name, 
    const QString& description,
    double weight,
    const QList<QVariantMap>& variants, 
    const QString& productCode, 
    int categoryId, 
    const QList<int>& subcategoryIds, 
    const QStringList& tags, 
    const QStringList& imageFiles,

    int quantity, 
    double price, 
    const QString& currency, 
    const QString& condition, 
    const QString& location, 
    int quantityPerOrder, 
    /*int paymentMethod,*/ 
    const QList<int>& paymentCoins, 
    const QList<int>& paymentOptions, 
    const QList<int>& deliveryOptions,
    const QList<int>& shippingOptions,
    const QList<QVariantMap>& shippingCosts,
    const QList<QVariantMap>& customRates
) {
    if (!_user || !_user->has_wallet() || isPublishing() ||
        imageFiles.isEmpty() || imageFiles.first().isEmpty()) return false;

    std::vector<ProductVariant> variantsList;
    for (const QVariantMap& variantMap : variants) {
        ProductVariant variant;
        ProductVariantInfo info;
        
        for (auto it = variantMap.begin(); it != variantMap.end(); ++it) {
            std::string key = it.key().toStdString();
            
            if (key == "options" && it.value().canConvert<QVariantMap>()) {
                QVariantMap optionsMap = it.value().toMap();
                for (auto optIt = optionsMap.begin(); optIt != optionsMap.end(); ++optIt) {
                    variant.options[optIt.key().toStdString()] = optIt.value().toString().toStdString();
                }
            }
            else if (key == "condition") {
                info.condition = it.value().toString().toStdString();
            }
            else if (key == "weight") {
                bool ok = false;
                double w = it.value().toDouble(&ok); // .toInt(&ok) or .toDouble(&ok) attempts the conversion and sets ok to true or false based on success
                if (ok) info.weight = w;
            } 
            else if (key == "price") {
                bool ok = false;
                double p = it.value().toDouble(&ok);
                if (ok) info.price = p;
            }
            else if (key == "quantity") {
                bool ok = false;
                int q = it.value().toInt(&ok);
                if (ok) info.quantity = q;
            }
            else if (key == "product_code") {
                info.product_code = it.value().toString().toStdString();
            }
            else if (key == "images") {
                // TODO:
            }
            else if (key == "image_index") {
                bool ok = false;
                int idx = it.value().toInt(&ok);
                if (ok) info.image_index = idx;
            }
            else {
                // Assume it's an option key with a string value (works with non-nested flat options e.g. {"option": "Color", "value": "Red"})
                QString optionValue = it.value().toString();
                if (!optionValue.isEmpty()) {
                    variant.options[key] = optionValue.toStdString();
                }
            }
        }
        variant.info = std::move(info);
        variantsList.push_back(std::move(variant));
    }
    
    std::set<int> subcategoryIdsSet;
    for(const int& subcategoryId : subcategoryIds) {
        subcategoryIdsSet.insert(subcategoryId);
    }
    
    std::set<std::string> tagsSet;
    for (const QString& tag : tags) {
        tagsSet.insert(tag.toStdString());
    }
    
    std::set<PaymentCoin> paymentCoinsSet;
    for(const int& paymentCoin : paymentCoins) {
        paymentCoinsSet.insert(static_cast<PaymentCoin>(paymentCoin));
    }
    
    std::set<PaymentOption> paymentOptionsSet;
    for(const int& paymentOption : paymentOptions) {
        paymentOptionsSet.insert(static_cast<PaymentOption>(paymentOption));
    }
    
    std::set<DeliveryOption> deliveryOptionsSet;
    for(const int& deliveryOption : deliveryOptions) {
        deliveryOptionsSet.insert(static_cast<DeliveryOption>(deliveryOption));
    }
    
    std::set<ShippingOption> shippingOptionsSet;
    for(const int& shippingOption : shippingOptions) {
        shippingOptionsSet.insert(static_cast<ShippingOption>(shippingOption));
    }
    
    std::map<ShippingOption, double> shippingCostsMap;
    for (const QVariantMap& shippingCost : shippingCosts) {
        if(shippingCost.contains("shipping_option") && shippingCost.contains("cost")) {
            QVariant shipping_option = shippingCost.value("shipping_option");
            QVariant cost = shippingCost.value("cost");
            if(shipping_option.canConvert<int>() && cost.canConvert<double>()) {
                shippingCostsMap.insert({
                    static_cast<ShippingOption>(shipping_option.toInt()),
                    cost.toDouble()
                });
            }
        }
    }
    
    std::map<PaymentCoin, double> customRatesMap;
    for (const QVariantMap& customRate : customRates) {
        if(customRate.contains("payment_coin") && customRate.contains("rate")) {
            QVariant payment_coin = customRate.value("payment_coin");
            QVariant rate = customRate.value("rate");
            if(payment_coin.canConvert<int>() && rate.canConvert<double>()) {
                customRatesMap.insert({
                    static_cast<PaymentCoin>(payment_coin.toInt()),
                    rate.toDouble()
                });
            }
        }
    }
    
    if (needsCheck(Submit::Listing) || !beginSubmit(Submit::Listing)) return false;
    const auto session = submissionSession;
    try {
        const Product product{uuid::generate(), name.toStdString(), description.toStdString(), weight,
            variantsList, productCode.toStdString(), static_cast<unsigned int>(categoryId),
            subcategoryIdsSet, tagsSet, {}};
        auto listing = getSeller()->prepare_listing(product, quantity, price, currency.toStdString(),
            condition.toStdString(), location.toStdString(), quantityPerOrder, paymentCoinsSet,
            paymentOptionsSet, deliveryOptionsSet, shippingOptionsSet, shippingCostsMap, customRatesMap);
        auto write = std::make_shared<PendingWrite>();
        auto imageError = std::make_shared<int>(0);
        ListingsLoader::instance()->submit([listing = std::move(listing), imageFiles, imageError, write,
                                             cancelled = submissionCancelled](Client *client) mutable {
            return client && publishListing(*client, listing, imageFiles, *imageError, *cancelled, *write);
        }, this, [this, imageError, session, write](bool ok) {
            completeWrite(Submit::Listing, session, write, ok, *imageError);
        });
        return true;
    } catch (...) {
        finishSubmit(Submit::Listing, session);
        return false;
    }
}
//----------------------------------------------------------------
void neroshop::UserManager::delistProduct(const QString& listing_key) {
    delistProducts({listing_key});
}
//----------------------------------------------------------------
void neroshop::UserManager::delistProducts(const QStringList& listing_keys) {
    editInventory(listing_keys, std::nullopt);
}
//----------------------------------------------------------------
//----------------------------------------------------------------
int neroshop::UserManager::addToCart(const QString& listing_key, int quantity) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    if (isOrdering() || orderUnconfirmed()) return static_cast<int>(CartError::Missing);
    int error = _user->add_to_cart(listing_key.toStdString(), quantity);
    emit cartQuantityChanged(); // TODO: emit this when removing an item from the cart as well
    return error;
}
//----------------------------------------------------------------
//void removeFromCart(const QString& listing_key, int quantity) {}
//----------------------------------------------------------------
//----------------------------------------------------------------
void neroshop::UserManager::createOrder(const QString& shipping_address) {
    if (!beginSubmit(Submit::Order)) return;
    const auto session = submissionSession;
    try {
        auto snapshot = std::make_shared<const Cart>(*_user->get_cart());
        auto receipts = std::make_shared<Order::Receipts>();
        const auto owner = _user->get_id();
        auto previous = pendingOrders.find(owner);
        if (previous != pendingOrders.end()) {
            receipts->pending = previous->second->pending;
            receipts->deferred = previous->second->deferred;
        }
        const auto path = get_default_database_path() + "/" + NEROSHOP_USERDATA_FILENAME;
        ListingsLoader::instance()->submit([snapshot, receipts, path, cancelled = submissionCancelled,
                                            address = shipping_address.toStdString()](Client *client) {
            if (!client || *cancelled) return false;
            sqlite3 *db = nullptr;
            const auto status = sqlite3_open_v2(path.c_str(), &db, SQLITE_OPEN_READWRITE, nullptr);
            std::unique_ptr<sqlite3, decltype(&sqlite3_close)> connection(db, sqlite3_close);
            if (status != SQLITE_OK || sqlite3_busy_timeout(db, 5000) != SQLITE_OK) return false;
            Order::submit(*snapshot, address, *client, db, *receipts, cancelled.get());
            return !receipts->confirmed.empty();
        }, this, [this, snapshot, receipts, session, owner](bool) {
            // An exception or lost response for a later seller does not undo a
            // receipt for an earlier one. Apply only those already confirmed.
            QPointer<UserManager> self(this);
            if (receipts->pending || !receipts->deferred.empty()) pendingOrders[owner] = receipts;
            else pendingOrders.erase(owner);
            if (_user && _user->get_id() == owner && owner == snapshot->get_owner_id()) {
                // A new login can have loaded the same cart before its old receipt arrived.
                Order::apply(*_user->get_cart(), *snapshot, *receipts);
                emit cartQuantityChanged();
            }
            if (self && session == submissionSession && _user && _user->get_id() == owner) {
                auto& history = _user->order_list;
                history.insert(history.end(), receipts->confirmed.begin(), receipts->confirmed.end());
                if (!receipts->confirmed.empty()) emit ordersChanged();
            }
            if (self) finishSubmit(Submit::Order, session);
        });
    } catch (...) {
        finishSubmit(Submit::Order, session);
    }
}
//----------------------------------------------------------------
//----------------------------------------------------------------
void neroshop::UserManager::rateItem(const QString& product_id, int stars, const QString& comments)
{
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    auto seller = dynamic_cast<neroshop::Seller *>(_user.get());

    std::string signature = seller->get_wallet()->sign_message(comments.toStdString(), monero_message_signature_type::SIGN_WITH_SPEND_KEY);
    std::cout << "Signed: \033[33m" << signature << "\033[0m" << std::endl;
    
    _user->rate_item(product_id.toStdString(), stars, comments.toStdString(), signature);//signature.toStdString());
}
//----------------------------------------------------------------
void neroshop::UserManager::rateSeller(const QString& seller_id, int score, const QString& comments)
{
    if (!_user || !_user->has_wallet()) return;
    if (needsCheck(Submit::Rating) || !beginSubmit(Submit::Rating)) return;
    const auto session = submissionSession;
    try {
        const auto path = get_default_database_path() + "/" + NEROSHOP_DATABASE_FILENAME;
        const auto text = comments.toStdString();
        auto request = std::make_shared<SellerRatingRequest>(_user->get_id(), seller_id.toStdString(),
            score, text, _user->get_wallet()->sign_message(text, monero_message_signature_type::SIGN_WITH_SPEND_KEY));
        ListingsLoader::instance()->submit([request, path, cancelled = submissionCancelled](Client *client) {
            return client && !*cancelled && request->lookup(path, [client, cancelled](const auto& key, auto& value) {
                return !*cancelled && readValue(*client, key, value);
            });
        }, this, [this, request, session](bool found) {
            try {
                if (found && session == submissionSession && _user && _user->has_wallet() &&
                    _user->get_id() == request->rating.rater_id && request->prepare(*_user->get_wallet())) {
                    auto write = std::make_shared<PendingWrite>();
                    ListingsLoader::instance()->submit([request, write, cancelled = submissionCancelled](Client *client) {
                        return client && !*cancelled && request->send(*client, write.get());
                    }, this, [this, session, write](bool ok) {
                        completeWrite(Submit::Rating, session, write, ok);
                    });
                    return;
                }
            } catch (...) {
                log_error("Failed to prepare seller rating");
            }
            finishSubmit(Submit::Rating, session);
        });
    } catch (...) {
        finishSubmit(Submit::Rating, session);
    }
}
//----------------------------------------------------------------
//----------------------------------------------------------------
void neroshop::UserManager::addToFavorites(const QString& listing_key) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    _user->add_to_favorites(listing_key.toStdString());
}
//----------------------------------------------------------------
void neroshop::UserManager::removeFromFavorites(const QString& listing_key) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    _user->remove_from_favorites(listing_key.toStdString());
}
//----------------------------------------------------------------
bool neroshop::UserManager::hasFavorited(const QString& listing_key) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    return _user->has_favorited(listing_key.toStdString());
}
//----------------------------------------------------------------
//----------------------------------------------------------------
void neroshop::UserManager::uploadAvatar(const QString& filename) {
    if (!_user)
        throw std::runtime_error("neroshop::User is not initialized");
    _user->upload_avatar(filename.toStdString());
}
//----------------------------------------------------------------
bool neroshop::UserManager::sendMessage(const QString& recipient_id, const QString& content,
                                        const QString& public_key) {
    if (!_user || !_user->has_wallet()) return false;
    if (needsCheck(Submit::Message) || !beginSubmit(Submit::Message)) return false;
    const auto session = submissionSession;
    try {
        const auto sender = _user->get_id();
        const auto text = content.toStdString();
        const auto signature = _user->get_wallet()->sign_message(text,
            monero_message_signature_type::SIGN_WITH_SPEND_KEY);
        auto write = std::make_shared<PendingWrite>();
        ListingsLoader::instance()->submit([sender, text, signature, write, recipient = recipient_id.toStdString(),
                                           key = public_key.toStdString(), cancelled = submissionCancelled](Client *client) {
            return client && !*cancelled && User::submit_message(*client, sender, recipient, text, key, signature, write.get());
        }, this, [this, session, write](bool ok) {
            completeWrite(Submit::Message, session, write, ok);
        });
        return true;
    } catch (...) {
        finishSubmit(Submit::Message, session);
        return false;
    }
}
//----------------------------------------------------------------
QVariantMap neroshop::UserManager::decryptMessage(const QString& content_encoded, const QString& sender_encoded) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    std::pair<std::string, std::string> message_decrypted = _user->decrypt_message(content_encoded.toStdString(), sender_encoded.toStdString());
    
    QVariantMap message;
    message["content"] = QString::fromStdString(message_decrypted.first);
    message["sender_id"] = QString::fromStdString(message_decrypted.second);
    return message;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
void neroshop::UserManager::setStockQuantity(const QString& listing_key, int quantity) {
    if (quantity < 0 || quantity > 999999999) return;
    editInventory({listing_key}, quantity);
}

void neroshop::UserManager::editInventory(QStringList keys, std::optional<int> quantity) {
    keys.removeAll(QString());
    keys.removeDuplicates();
    const auto session = submissionSession;
    if (!_user || !_user->has_wallet() || keys.isEmpty() || !beginSubmit(Submit::Inventory)) return;
    editNextInventoryItem(std::move(keys), quantity, session);
}

// Process one selected item at a time. The loader owns both IPC connections,
// while verification and signing stay on the thread that owns the wallet.
void neroshop::UserManager::editNextInventoryItem(QStringList keys, std::optional<int> quantity, quint64 session) {
    if (keys.isEmpty() || session != submissionSession || !_user) {
        QPointer<UserManager> self(this);
        if (session == submissionSession && _user) {
            emit productsCountChanged();
            if (self && session == submissionSession) emit inventoryChanged();
        }
        if (self) finishSubmit(Submit::Inventory, session);
        return;
    }
    try {
        const auto key = keys.takeFirst().toStdString();
        auto value = std::make_shared<std::string>();
        auto next = [this, keys = std::move(keys), quantity, session](bool) mutable {
            editNextInventoryItem(std::move(keys), quantity, session);
        };
        ListingsLoader::instance()->submit([key, value, cancelled = submissionCancelled](Client* client) {
            return client && !*cancelled && readValue(*client, key, *value);
        }, this, [this, session, key, value, quantity, next = std::move(next)](bool found) mutable {
            try {
                if (found && session == submissionSession && _user && _user->has_wallet() &&
                    prepareInventoryEdit(*value, *_user->get_wallet(), quantity,
                        quantity ? timestamp::get_current_utc_timestamp() : std::string{})) {
                    ListingsLoader::instance()->submit([key, value, quantity, cancelled = submissionCancelled](Client* client) {
                        if (!client || *cancelled) return false;
                        return quantity ? updateValue(*client, key, *value) : removeValue(*client, key);
                    }, this, next);
                    return;
                }
            } catch (...) {
                log_error("Could not prepare inventory change");
            }
            next(false);
        });
    } catch (...) {
        finishSubmit(Submit::Inventory, session);
    }
}
//----------------------------------------------------------------
//----------------------------------------------------------------    
neroshop::User * neroshop::UserManager::getUser() const {
    return _user.get();
}
//----------------------------------------------------------------
neroshop::Seller * neroshop::UserManager::getSeller() const {
    return static_cast<neroshop::Seller *>(_user.get());
}
//----------------------------------------------------------------
QString neroshop::UserManager::getId() const {
    if (!_user)
        throw std::runtime_error("neroshop::User is not initialized");
    return QString::fromStdString(_user->get_id());
}
//----------------------------------------------------------------
int neroshop::UserManager::getProductsCount() const {
    if (!_user)
        throw std::runtime_error("neroshop::User is not initialized");
    auto seller = dynamic_cast<neroshop::Seller *>(_user.get());
    return seller->get_products_count();
}
//----------------------------------------------------------------
int neroshop::UserManager::getReputation() const {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    auto seller = dynamic_cast<neroshop::Seller *>(_user.get());
    return seller->get_reputation();
}
//----------------------------------------------------------------
//----------------------------------------------------------------
int neroshop::UserManager::getCartQuantity() const {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    return _user->get_cart()->get_quantity();//(_user->get_id());
}
//----------------------------------------------------------------
//----------------------------------------------------------------
// This code causes the images to not load for some reason unless the app is restarted. Edit: fixed
QVariantList neroshop::UserManager::getInventory(int sorting) const {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    
    Client * client = Client::get_main_client();
    
    neroshop::db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    std::string command = "SELECT DISTINCT key FROM mappings WHERE search_term = ?1 AND content = 'listing'";
    sqlite3_stmt * stmt = nullptr;
    // Prepare (compile) statement
    if(sqlite3_prepare_v2(database->get_handle(), command.c_str(), -1, &stmt, nullptr) != SQLITE_OK) {
        neroshop::log_error("sqlite3_prepare_v2: " + std::string(sqlite3_errmsg(database->get_handle())));
        return {};
    }
    // Bind user_id to TEXT
    std::string user_id = _user->get_id();
    if(sqlite3_bind_text(stmt, 1, user_id.c_str(), user_id.length(), SQLITE_STATIC) != SQLITE_OK) {
        neroshop::log_error("sqlite3_bind_text (arg: 1): " + std::string(sqlite3_errmsg(database->get_handle())));
        sqlite3_finalize(stmt);
        return {};
    }    
    // Check whether the prepared statement returns no data (for example an UPDATE)
    if(sqlite3_column_count(stmt) == 0) {
        neroshop::log_error("No data found. Be sure to use an appropriate SELECT statement");
        return {};
    }
    
    QVariantList inventory_array;
    // Get all table values row by row
    while(sqlite3_step(stmt) == SQLITE_ROW) {
        QVariantMap inventory_object; // Create an object for each row
        QVariantList product_images;
        QStringList product_categories;

        for(int i = 0; i < sqlite3_column_count(stmt); i++) {
            std::string column_value = (sqlite3_column_text(stmt, i) == nullptr) ? "NULL" : reinterpret_cast<const char *>(sqlite3_column_text(stmt, i));//std::cout << column_value  << " (" << i << ")" << std::endl;
            if(column_value == "NULL") continue; // Skip invalid columns
            QString key = QString::fromStdString(column_value);
            
            // Get the value of the corresponding key from the DHT
            std::vector<uint8_t> response;
            client->get(key.toStdString(), response);
            // Skip empty and invalid responses
            if(response.empty()) continue;
            #if defined(NEROSHOP_USE_PROTOBUF)
            neroshop::DhtMessage resp_msg;
            if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size()))) {
                continue; // Parsing error, skip to next iteration
            }
            if (resp_msg.has_error()) {
                log_trace("Received error (get): {}", resp_msg.error().DebugString());
                // Remove obsolete keys from our datastore
                std::vector<uint8_t> response2;
                client->remove(key.toStdString(), response2);
                neroshop::DhtMessage resp_msg2;
                if (resp_msg2.ParseFromArray(response2.data(), static_cast<int>(response2.size()))) {
                    if(resp_msg2.has_response()) log_info("Removed key {}", key.toStdString());//log_trace("Received response (remove): {}", resp_msg2.response().DebugString());
                }
                //emit productsCountChanged();
                //emit inventoryChanged();
                continue; // Key is lost or missing from DHT, skip to next iteration
            } else if(resp_msg.has_response()) {
                log_trace("Received response (get): {}", resp_msg.response().DebugString());
            }
            
            const auto& payload = resp_msg.response().response();
            const auto& data_map = payload.data();
            if (data_map.find("value") != data_map.end()) {
                std::string value = data_map.at("value");
            #endif
                nlohmann::json value_obj = nlohmann::json::parse(value);
                assert(value_obj.is_object());//std::cout << value_obj.dump(4) << "\n";
                std::string metadata = value_obj["metadata"].get<std::string>();
                if (metadata != "listing") { std::cerr << "Invalid metadata. \"listing\" expected, got \"" << metadata << "\" instead\n"; continue; }
                inventory_object.insert("key", key);
                inventory_object.insert("listing_uuid", QString::fromStdString(value_obj["id"].get<std::string>()));
                inventory_object.insert("seller_id", QString::fromStdString(value_obj["seller_id"].get<std::string>()));
                inventory_object.insert("quantity", value_obj["quantity"].get<int>());
                inventory_object.insert("price", value_obj["price"].get<double>());
                inventory_object.insert("currency", QString::fromStdString(value_obj["currency"].get<std::string>()));
                inventory_object.insert("condition", QString::fromStdString(value_obj["condition"].get<std::string>()));
                if(value_obj.contains("location") && value_obj["location"].is_string()) {
                    inventory_object.insert("location", QString::fromStdString(value_obj["location"].get<std::string>()));
                }
                inventory_object.insert("date", QString::fromStdString(value_obj["date"].get<std::string>()));
                if(value_obj.contains("quantity_per_order") && value_obj["quantity_per_order"].is_number_integer()) {
                    inventory_object.insert("quantity_per_order", value_obj["quantity_per_order"].get<int>());
                }
                if(value_obj.contains("payment_coins") && value_obj["payment_coins"].is_array()) {
                    const auto& payment_coins_array = value_obj["payment_coins"];
                    QStringList paymentCoinsList;
                    for (const auto& payment_coin : payment_coins_array) {
                        if(payment_coin.is_string()) {
                            paymentCoinsList << QString::fromStdString(payment_coin);
                        }
                    }
                    inventory_object.insert("payment_coins", paymentCoinsList);
                }
                if(value_obj.contains("payment_options") && value_obj["payment_options"].is_array()) {
                    const auto& payment_options_array = value_obj["payment_options"];
                    QStringList paymentOptionsList;
                    for (const auto& payment_option : payment_options_array) {
                        if(payment_option.is_string()) {
                            paymentOptionsList << QString::fromStdString(payment_option);
                        }
                    }
                    inventory_object.insert("payment_options", paymentOptionsList);
                }
                if(value_obj.contains("delivery_options") && value_obj["delivery_options"].is_array()) {
                    const auto& delivery_options_array = value_obj["delivery_options"];
                    QStringList deliveryOptionsList;
                    for (const auto& delivery_option : delivery_options_array) {
                        if(delivery_option.is_string()) {
                            deliveryOptionsList << QString::fromStdString(delivery_option);
                        }
                    }
                    inventory_object.insert("delivery_options", deliveryOptionsList);
                }                
                if(value_obj.contains("shipping_options") && value_obj["shipping_options"].is_array()) {
                    const auto& shipping_options_array = value_obj["shipping_options"];
                    QStringList shippingOptionsList;
                    for (const auto& shipping_option : shipping_options_array) {
                        if(shipping_option.is_string()) {
                            shippingOptionsList << QString::fromStdString(shipping_option);
                        }
                    }
                    inventory_object.insert("shipping_options", shippingOptionsList);
                }
                if(value_obj.contains("expiration_date") && value_obj["expiration_date"].is_string()) {
                    inventory_object.insert("expiration_date", QString::fromStdString(value_obj["expiration_date"].get<std::string>()));
                }
                assert(value_obj["product"].is_object());
                const auto& product_obj = value_obj["product"];
                ////inventory_object.insert("product_uuid", QString::fromStdString(product_obj["id"].get<std::string>()));
                inventory_object.insert("product_name", QString::fromStdString(product_obj["name"].get<std::string>()));
                inventory_object.insert("product_description", QString::fromStdString(product_obj["description"].get<std::string>()));
                // product category and subcategories
                std::string category = product_obj["category"].get<std::string>();
                product_categories.append(QString::fromStdString(category));
                if (product_obj.contains("subcategories") && product_obj["subcategories"].is_array()) {
                    const auto& subcategories_array = product_obj["subcategories"];
                    for (const auto& subcategory : subcategories_array) {
                        if (subcategory.is_string()) {
                            product_categories.append(QString::fromStdString(subcategory.get<std::string>()));
                        }
                    }
                }
                inventory_object.insert("product_categories", product_categories);
                //inventory_object.insert("", QString::fromStdString(product_obj[""].get<std::string>()));
                // product variant_options
                if (product_obj.contains("variants") && product_obj["variants"].is_array()) {
                    QVariantList variantList;
                    const auto& variants_array = product_obj["variants"];
    
                    for (const auto& variant_obj : variants_array) {
                        if (!variant_obj.is_object()) continue;

                        QVariantMap variantMap;

                        // Parse "options" map
                        if (variant_obj.contains("options") && variant_obj["options"].is_object()) {
                            QVariantMap optionsMap;
                            for (auto it = variant_obj["options"].begin(); it != variant_obj["options"].end(); ++it) {
                                if (it.value().is_string()) {
                                    optionsMap.insert(QString::fromStdString(it.key()), QString::fromStdString(it.value().get<std::string>()));
                                } else {
                                    // Just in case, convert other types to string too
                                    optionsMap.insert(QString::fromStdString(it.key()), QString::fromStdString(it.value().dump()));
                                }
                            }
                            variantMap.insert("options", optionsMap);
                        }
        
                        // Parse variant info fields
                        if (variant_obj.contains("weight")) {
                            if (variant_obj["weight"].is_number()) {
                                variantMap.insert("weight", variant_obj["weight"].get<double>());
                            } else if (variant_obj["weight"].is_string()) {
                                bool ok = false;
                                double w = QString::fromStdString(variant_obj["weight"].get<std::string>()).toDouble(&ok);
                                if (ok) variantMap.insert("weight", w);
                            }
                        }
                        
                        if (variant_obj.contains("price")) {
                            if (variant_obj["price"].is_number()) {
                                variantMap.insert("price", variant_obj["price"].get<double>());
                            }
                        }

                        if (variant_obj.contains("quantity")) {
                            if (variant_obj["quantity"].is_number_integer()) {
                                variantMap.insert("quantity", variant_obj["quantity"].get<int>());
                            }
                        }

                        if (variant_obj.contains("product_code") && variant_obj["product_code"].is_string()) {
                            variantMap.insert("product_code", QString::fromStdString(variant_obj["product_code"].get<std::string>()));
                        }

                        if (variant_obj.contains("image_index")) {
                            if (variant_obj["image_index"].is_number_integer()) {
                                variantMap.insert("image_index", variant_obj["image_index"].get<int>());
                            }
                        }

                        if (variant_obj.contains("images") && variant_obj["images"].is_array()) {
                            /*QStringList imagesList;
                            for (const auto& img : variant_obj["images"]) {
                                if (img.is_string()) {
                                    imagesList.append(QString::fromStdString(img.get<std::string>()));
                                }
                            }
                            variantMap.insert("images", imagesList);*/ // <-- will deal with this another time...
                        }

                        variantList.append(variantMap);
                    }
                    inventory_object.insert("product_variants", variantList);
                }
                // product images
                if (product_obj.contains("images") && product_obj["images"].is_array()) {
                    const auto& images_array = product_obj["images"];
                    for (const auto& image : images_array) {
                        if (image.contains("name") && image.contains("id")) {
                            const auto& image_name = image["name"].get<std::string>();
                            const auto& image_id = image["id"].get<int>();
                            QVariantMap image_map;
                            image_map.insert("name", QString::fromStdString(image_name));
                            image_map.insert("id", image_id);
                            product_images.append(image_map);
                        }
                    }
                    inventory_object.insert("product_images", product_images);
                }
                if (product_obj.contains("thumbnail") && product_obj["thumbnail"].is_string()) {
                    inventory_object.insert("product_thumbnail", QString::fromStdString(product_obj["thumbnail"].get<std::string>()));
                }
            }
            if(inventory_object.isEmpty()) continue; // the answer had no value
            inventory_array.append(inventory_object);
        }
    }
        
    sqlite3_finalize(stmt);
        
    switch(sorting) {
        case static_cast<int>(EnumWrapper::Sorting::SortNone):
            std::cout << "SortNone (" << static_cast<int>(EnumWrapper::Sorting::SortNone) << ") selected\n";
            break;
        case static_cast<int>(EnumWrapper::Sorting::SortByAvailability): // Filter items with quantity less than 1
            std::cout << "SortByAvailability (" << static_cast<int>(EnumWrapper::Sorting::SortByAvailability) << ") selected\n";
            inventory_array.erase(std::remove_if(inventory_array.begin(), inventory_array.end(), [](const QVariant& variant) {
                const QVariantMap& inventory_object = variant.toMap();
                return inventory_object.value("quantity").toInt() < 1;
            }), inventory_array.end());
            break;
        case static_cast<int>(EnumWrapper::Sorting::SortByQuantitySmallest):
            std::sort(inventory_array.begin(), inventory_array.end(), [](const QVariant& a, const QVariant& b) {
                const QVariantMap& itemA = a.toMap();
                const QVariantMap& itemB = b.toMap();
                return itemA.value("quantity").toInt() < itemB.value("quantity").toInt();
            });
            break;            
        case static_cast<int>(EnumWrapper::Sorting::SortByQuantityBiggest):
            std::sort(inventory_array.begin(), inventory_array.end(), [](const QVariant& a, const QVariant& b) {
                const QVariantMap& itemA = a.toMap();
                const QVariantMap& itemB = b.toMap();
                return itemA.value("quantity").toInt() > itemB.value("quantity").toInt();
            });     
            break;
        case static_cast<int>(EnumWrapper::Sorting::SortByDateOldest):
            std::sort(inventory_array.begin(), inventory_array.end(), [](const QVariant& a, const QVariant& b) {
                QVariantMap listingA = a.toMap();
                QVariantMap listingB = b.toMap();
                QString dateA = listingA["date"].toString();
                QString dateB = listingB["date"].toString();
                
                // Convert 'Z' to UTC+0 offset
                if (dateA.endsWith("Z")) {
                    dateA.replace(dateA.length() - 1, 1, "+00:00");
                }
                if (dateB.endsWith("Z")) {
                    dateB.replace(dateB.length() - 1, 1, "+00:00");
                }
                
                QDateTime dateTimeA = QDateTime::fromString(dateA, Qt::ISODateWithMs);
                QDateTime dateTimeB = QDateTime::fromString(dateB, Qt::ISODateWithMs);

                return dateTimeA < dateTimeB;
            });
            break;
        case static_cast<int>(EnumWrapper::Sorting::SortByDateNewest):
            std::sort(inventory_array.begin(), inventory_array.end(), [](const QVariant& a, const QVariant& b) {
                QVariantMap listingA = a.toMap();
                QVariantMap listingB = b.toMap();
                QString dateA = listingA["date"].toString();
                QString dateB = listingB["date"].toString();
                
                // Convert 'Z' to UTC+0 offset
                if (dateA.endsWith("Z")) {
                    dateA.replace(dateA.length() - 1, 1, "+00:00");
                }
                if (dateB.endsWith("Z")) {
                    dateB.replace(dateB.length() - 1, 1, "+00:00");
                }
                
                QDateTime dateTimeA = QDateTime::fromString(dateA, Qt::ISODateWithMs);
                QDateTime dateTimeB = QDateTime::fromString(dateB, Qt::ISODateWithMs);

                return dateTimeA > dateTimeB;
            });
            break;            
        case static_cast<int>(EnumWrapper::Sorting::SortByPriceLowest):
            std::sort(inventory_array.begin(), inventory_array.end(), [](const QVariant& a, const QVariant& b) {
                QVariantMap listingA = a.toMap();
                QVariantMap listingB = b.toMap();
                return listingA["price"].toDouble() < listingB["price"].toDouble();
            });
            break;
        case static_cast<int>(EnumWrapper::Sorting::SortByPriceHighest):
            std::sort(inventory_array.begin(), inventory_array.end(), [](const QVariant& a, const QVariant& b) {
                QVariantMap listingA = a.toMap();
                QVariantMap listingB = b.toMap();
                return listingA["price"].toDouble() > listingB["price"].toDouble();
            });
            break;             
        /*case static_cast<int>(EnumWrapper::Sorting::SortByName):
            std::cout << "SortByName (" << SortByName << ") selected\n";
            command = "SELECT DISTINCT * FROM listings JOIN products ON products.uuid = listings.product_id JOIN images ON images.product_id = listings.product_id WHERE seller_id = $1 GROUP BY images.product_id;";
            break;*/
        /*case static_cast<int>(EnumWrapper::Sorting::) :
            std::cout << "Sort? (" << ? << ") selected\n";
            break;*/
        default:
            std::cout << "default: SortNone (" << static_cast<int>(EnumWrapper::Sorting::SortNone) << ") selected\n";
            break;
    }

    return inventory_array;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QVariantList neroshop::UserManager::getMessages() const {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    Client * client = Client::get_main_client();
    
    neroshop::db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    std::string command = "SELECT DISTINCT key FROM mappings WHERE search_term = ?1 AND content = 'message'";
    sqlite3_stmt * stmt = nullptr;
    // Prepare (compile) statement
    if(sqlite3_prepare_v2(database->get_handle(), command.c_str(), -1, &stmt, nullptr) != SQLITE_OK) {
        neroshop::log_error("sqlite3_prepare_v2: " + std::string(sqlite3_errmsg(database->get_handle())));
        return {};
    }
    // Bind user_id to TEXT
    std::string user_id = _user->get_id();
    if(sqlite3_bind_text(stmt, 1, user_id.c_str(), user_id.length(), SQLITE_STATIC) != SQLITE_OK) {
        neroshop::log_error("sqlite3_bind_text (arg: 1): " + std::string(sqlite3_errmsg(database->get_handle())));
        sqlite3_finalize(stmt);
        return {};
    }    
    
    QVariantList messages_array;
    // Get all table values row by row
    while(sqlite3_step(stmt) == SQLITE_ROW) {
        QVariantMap message_object; // Create an object for each row

        for(int i = 0; i < sqlite3_column_count(stmt); i++) {
            std::string column_value = (sqlite3_column_text(stmt, i) == nullptr) ? "NULL" : reinterpret_cast<const char *>(sqlite3_column_text(stmt, i));//std::cout << column_value  << " (" << i << ")" << std::endl;
            if(column_value == "NULL") continue; // Skip invalid columns
            QString key = QString::fromStdString(column_value);
            
            // Get the value of the corresponding key from the DHT
            std::vector<uint8_t> response;
            client->get(key.toStdString(), response);
            // Skip empty and invalid responses
            if(response.empty()) continue;
            #if defined(NEROSHOP_USE_PROTOBUF)
            neroshop::DhtMessage resp_msg;
            if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size()))) {
                continue; // Parsing error, skip to next iteration
            }
            if (resp_msg.has_error()) {
                log_trace("Received error (get): {}", resp_msg.error().DebugString());
                // Remove obsolete keys from our datastore
                std::vector<uint8_t> response2;
                client->remove(key.toStdString(), response2);
                neroshop::DhtMessage resp_msg2;
                if (resp_msg2.ParseFromArray(response2.data(), static_cast<int>(response2.size()))) {
                    if(resp_msg2.has_response()) log_info("Removed key {}", key.toStdString());//log_trace("Received response (remove): {}", resp_msg2.response().DebugString());
                }
                continue; // Key is lost or missing from DHT, skip to next iteration
            } else if(resp_msg.has_response()) {
                log_trace("Received response (get): {}", resp_msg.response().DebugString());
            }
            
            const auto& payload = resp_msg.response().response();
            const auto& data_map = payload.data();
            if (data_map.find("value") != data_map.end()) {
                std::string value = data_map.at("value");
            #endif
                nlohmann::json value_obj = nlohmann::json::parse(value);
                assert(value_obj.is_object());//std::cout << value_obj.dump(4) << "\n";
                std::string metadata = value_obj["metadata"].get<std::string>();
                if (metadata != "message") { std::cerr << "Invalid metadata. \"message\" expected, got \"" << metadata << "\" instead\n"; continue; }
                message_object.insert("key", key);
                std::string content = value_obj["content"].get<std::string>();
                std::string sender_id = value_obj["sender_id"].get<std::string>();
                auto message_decrypted = _user->decrypt_message(content, sender_id);
                message_object.insert("content", QString::fromStdString(message_decrypted.first));
                message_object.insert("sender_id", QString::fromStdString(message_decrypted.second));
                message_object.insert("recipient_id", QString::fromStdString(value_obj["recipient_id"].get<std::string>()));
                message_object.insert("timestamp", QString::fromStdString(value_obj["timestamp"].get<std::string>()));
                std::string signature = value_obj["signature"].get<std::string>();
                auto verified = _user->get_wallet()->get_monero_wallet()->verify_message(message_decrypted.first, message_decrypted.second, signature).m_is_good;
                message_object.insert("verified", verified);
            }
            if(message_object.isEmpty()) continue; // the answer had no value
            messages_array.append(message_object);
        }
    }
    
    std::sort(messages_array.begin(), messages_array.end(), [](const QVariant& a, const QVariant& b) {
        QVariantMap mapA = a.toMap();
        QVariantMap mapB = b.toMap();
        QString timestampA = mapA.value("timestamp").toString();
        QString timestampB = mapB.value("timestamp").toString();
        
        // Convert 'Z' to UTC+0 offset
        if (timestampA.endsWith("Z")) {
            timestampA.replace(timestampA.length() - 1, 1, "+00:00");
        }
        if (timestampB.endsWith("Z")) {
            timestampB.replace(timestampB.length() - 1, 1, "+00:00");
        }
                
        QDateTime dateTimeA = QDateTime::fromString(timestampA, Qt::ISODateWithMs);
        QDateTime dateTimeB = QDateTime::fromString(timestampB, Qt::ISODateWithMs);
        
        return dateTimeA > dateTimeB;
    });
    
    sqlite3_finalize(stmt);
    
    return messages_array;
}
//----------------------------------------------------------------
QVariantList neroshop::UserManager::getMessages(const QString& sender_id) const {
    QVariantList allMessages = getMessages();
    QVariantList filteredMessages;

    // Filter the messages based on the specified sender_id
    for (const QVariant &message : allMessages) {
        QVariantMap messageMap = message.toMap();
        if (messageMap["sender_id"].toString() == sender_id) {
            filteredMessages.append(messageMap);
        }
    }

    return filteredMessages;
}
//----------------------------------------------------------------
QVariantList neroshop::UserManager::getMessages(const QString& sender_id, const QVariantList& messages) const {
    QVariantList filteredMessages;

    // Filter the messages based on the specified sender_id
    for (const QVariant &message : messages) {
        QVariantMap messageMap = message.toMap();
        if (messageMap["sender_id"].toString() == sender_id) {
            filteredMessages.append(messageMap);
        }
    }

    return filteredMessages;
}
//----------------------------------------------------------------
int neroshop::UserManager::getMessagesCount() const {
    neroshop::db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    std::string command = "SELECT COUNT(DISTINCT key) FROM mappings WHERE search_term = ?1 AND content = 'message'";
    int messages_count = database->get_integer_params(command, { _user->get_id() });
    //emit messagesCountChanged();
    return messages_count;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
bool neroshop::UserManager::isUserLogged() const {
    return (_user.get() != nullptr);
}
//----------------------------------------------------------------
// to allow seller to use user functions: dynamic_cast<Seller *>(user)
