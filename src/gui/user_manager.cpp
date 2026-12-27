#include "user_manager.hpp"
#include "inbox.hpp"
#include "messages_model.hpp"
#include "../neroshop_config.hpp"

#include <QDateTime>

#include "../core/market/cart.hpp"
#include "../core/market/category.hpp"
#include "../core/database/database.hpp"
#include "../core/protocol/transport/client.hpp"
#include "../core/tools/logger.hpp"
#include "../core/protocol/rpc/protobuf.hpp"

neroshop::UserManager::UserManager(QObject *parent) : QObject(parent)
{
    // Should user not be initialized until they are logged in or?
    ////user = std::make_unique<neroshop::Seller>();
}

neroshop::UserManager::~UserManager() {
#ifdef NEROSHOP_DEBUG
    std::cout << "user manager deleted\n";
#endif
}
//----------------------------------------------------------------
QString neroshop::UserManager::listProduct(
    const QString& name, 
    const QString& description,
    double weight,
    const QList<QVariantMap>& variants, 
    const QString& productCode, 
    int categoryId, 
    const QList<int>& subcategoryIds, 
    const QStringList& tags, 
    const QList<QVariantMap>& images,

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
    if (!_user)
        throw std::runtime_error("neroshop::User is not initialized");
    auto seller = dynamic_cast<neroshop::Seller *>(_user.get());
    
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
    
    std::vector<Image> imagesVector;
    for (const QVariantMap& imageMap : images) {
        Image image;
        std::vector<std::string> pieces;
        std::vector<unsigned char> data;
        
        if(imageMap.contains("name")) image.name = imageMap.value("name").toString().toStdString();
        if(imageMap.contains("size")) image.size = imageMap.value("size").toInt();
        if(imageMap.contains("id")) image.id = imageMap.value("id").toInt();
        if(imageMap.contains("source")) image.source = imageMap.value("source").toString().toStdString();
        if(imageMap.contains("pieces") && imageMap.value("pieces").canConvert<QStringList>()) {
            QStringList piecesList = imageMap.value("pieces").toStringList();
            for(const QString& pieceHashStr : piecesList) {
                pieces.push_back(pieceHashStr.toStdString());
            }
            image.pieces = pieces;
        }
        if(imageMap.contains("piece_size")) image.piece_size = imageMap.value("piece_size").toInt();
        if(imageMap.contains("data") && imageMap.value("data").canConvert<QByteArray>()) {
            QByteArray imageData = imageMap.value("data").toByteArray();
            data.reserve(imageData.size());  // Reserve space to avoid reallocations
            for (int i = 0; i < imageData.size(); ++i) {
                data.push_back(static_cast<unsigned char>(imageData.at(i)));
            }
            image.data = data;
        }
        if(imageMap.contains("width")) image.width = imageMap.value("width").toInt();
        if(imageMap.contains("height")) image.height = imageMap.value("height").toInt();
        
        imagesVector.push_back(image);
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
    
    auto listing_key = seller->list_item(
        name.toStdString(), 
        description.toStdString(),
        weight,
        variantsList, 
        productCode.toStdString(),
        categoryId, 
        subcategoryIdsSet,
        tagsSet,
        imagesVector,
        
        quantity, 
        price, 
        currency.toStdString(), 
        condition.toStdString(), 
        location.toStdString(), 
        quantityPerOrder, 
        /*static_cast<PaymentMethod>(paymentMethod),*/ 
        paymentCoinsSet, 
        paymentOptionsSet, 
        deliveryOptionsSet, 
        shippingOptionsSet,
        shippingCostsMap,
        customRatesMap
    );
    emit productsCountChanged();
    emit inventoryChanged();
    
    return QString::fromStdString(listing_key);
}
//----------------------------------------------------------------
void neroshop::UserManager::delistProduct(const QString& listing_key) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    auto seller = dynamic_cast<neroshop::Seller *>(_user.get());
    seller->delist_item(listing_key.toStdString());
    emit productsCountChanged();
    emit inventoryChanged();
}
//----------------------------------------------------------------
void neroshop::UserManager::delistProducts(const QStringList& listing_keys) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    auto seller = dynamic_cast<neroshop::Seller *>(_user.get());
    for(const auto& listing_key : listing_keys) {
        seller->delist_item(listing_key.toStdString());//std::cout << listing_key.toStdString() << " has been delisted\n";// <- may be "undefined"
    }
    emit productsCountChanged(); // Only emit the signal once we're done delisting all the products
    emit inventoryChanged();
}
//----------------------------------------------------------------
//----------------------------------------------------------------
int neroshop::UserManager::addToCart(const QString& listing_key, int quantity) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    int error = _user->add_to_cart(listing_key.toStdString(), quantity);
    emit cartQuantityChanged(); // TODO: emit this when removing an item from the cart as well
    return error;
}
//----------------------------------------------------------------
//void removeFromCart(const QString& listing_key, int quantity) {}
//----------------------------------------------------------------
//----------------------------------------------------------------
Q_INVOKABLE void neroshop::UserManager::createOrder(const QString& shipping_address) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    _user->create_order(shipping_address.toStdString());
    emit cartQuantityChanged();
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
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    auto seller = dynamic_cast<neroshop::Seller *>(_user.get());

    std::string signature = seller->get_wallet()->sign_message(comments.toStdString(), monero_message_signature_type::SIGN_WITH_SPEND_KEY);
    std::cout << "Signed: \033[33m" << signature << "\033[0m" << std::endl;
    
    _user->rate_seller(seller_id.toStdString(), score, comments.toStdString(), signature);//signature.toStdString());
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
void neroshop::UserManager::sendMessage(const QString& recipient_id, const QString& content, 
    const QString& public_key) {
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    _user->send_message(recipient_id.toStdString(), content.toStdString(), public_key.toStdString());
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
    if (!_user) throw std::runtime_error("neroshop::User is not initialized");
    auto seller = dynamic_cast<neroshop::Seller *>(_user.get());
    seller->set_stock_quantity(listing_key.toStdString(), quantity);
    emit productsCountChanged();
    emit inventoryChanged();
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
// InventoryModel reads the listing keys and filters the rows on the store page.
//----------------------------------------------------------------
//----------------------------------------------------------------
namespace neroshop {
namespace {

// Worker-local objects only. As in Node::verify, the verifier is an in-memory
// wallet with no keys from the active wallet and no daemon connection.
QVariantList decodeMessages(const MessagesModel::Batch& batch, const std::string& userId,
                            const std::string& privateKey, monero::monero_network_type network,
                            const std::string& file,
                            inbox::Verifier<monero::monero_wallet_full>& verifier) {
    auto db = inbox::open(file);
    User reader;
    reader.set_private_key(privateKey);
    auto decrypt = [&reader](const std::string& content, const std::string& sender) {
        return reader.decrypt_message(content, sender);
    };

    auto create = [network] {
        monero::monero_wallet_config config;
        config.m_path = "";
        config.m_password = "";
        config.m_network_type = network;
        return std::unique_ptr<monero::monero_wallet_full>(monero::monero_wallet_full::create_wallet(config, nullptr));
    };
    auto verify = [&](const std::string& content, const std::string& sender, const std::string& signature) {
        return verifier.check(create, [&](monero::monero_wallet_full& wallet) {
            return wallet.verify_message(content, sender, signature).m_is_good;
        });
    };

    QVariantList messages;
    for (const auto& entry : batch) {
        auto message = inbox::read(entry.second.toStdString(), userId, decrypt, verify);
        if (!message) continue;
        const auto name = inbox::displayName(db.get(), message->sender);
        messages.append(QVariantMap{
            {"key", entry.first},
            {"content", QString::fromStdString(message->content)},
            {"sender_id", QString::fromStdString(message->sender)},
            {"display_name", QString::fromStdString(name.empty() ? message->sender : name)},
            {"recipient_id", QString::fromStdString(userId)},
            {"timestamp", QString::fromStdString(message->timestamp)},
            {"verified", message->verified}
        });
    }
    return messages;
}

} // namespace

QObject* UserManager::getMessages(QObject* page) {
    if (!page) return nullptr;
    const auto refresh = [this] {
        const auto key = _user ? std::make_shared<const std::string>(_user->get_private_key()) : nullptr;
        if (!inboxModel->hasPages() || !key || key->empty()) {
            inboxModel->reload({}, {});
            return;
        }
        const auto userId = _user->get_id();
        const auto file = get_default_database_path() + "/" + NEROSHOP_DATABASE_FILENAME;
        const auto network = static_cast<monero::monero_network_type>(Wallet::get_network_type());
        inboxModel->reload([userId, file] {
            auto db = inbox::open(file);
            QStringList keys;
            for (const auto& value : inbox::keys(db.get(), userId)) keys.append(QString::fromStdString(value));
            return keys;
        }, [userId, key, network, file, verifier = messageVerifier](const MessagesModel::Batch& batch) {
            return decodeMessages(batch, userId, *key, network, file, *verifier);
        });
    };
    if (!inboxModel) {
        messageVerifier = std::make_shared<inbox::Verifier<monero::monero_wallet_full>>();
        inboxModel = new MessagesModel(this);
        connect(this, &UserManager::userChanged, inboxModel, refresh);
    }
    if (inboxModel->subscribe(page)) refresh();
    return inboxModel;
}

} // namespace neroshop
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
