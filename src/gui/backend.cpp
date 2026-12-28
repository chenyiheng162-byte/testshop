#include "backend.hpp"
#include "product_photo.hpp"
#include <QtConcurrent>

#include <QClipboard>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonParseError>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QFutureWatcher>
#include <QtConcurrent>
#include <QProcess> // Note: QProcess is not supported on VxWorks, iOS, tvOS, or watchOS.
#include <QUuid>
#include <QDateTime>
#include <QImage>
#include <QPixmap>
#include <QByteArray>
#include <QBuffer>
#include <QPainter>
#include <QImageReader>
#include <QImageWriter>

#include "../neroshop_config.hpp"
#ifdef Q_OS_WIN
#include "../core/tools/device.hpp"
#endif
#include "../core/version.hpp"
#include "../core/protocol/p2p/serializer.hpp"
#include "daemon_manager.hpp"
//#include "../core/market/cart.hpp"
#include "../core/protocol/transport/client.hpp"
#include "../core/protocol/transport/get_value.hpp"
#include "../core/price_api/currency_converter.hpp" // neroshop::Converter::is_supported_currency
#include "../core/price_api/currency_map.hpp"
#include "../core/crypto/sha3.hpp"
#include "../core/crypto/sha256.hpp" // sha256
#include "../core/database/database.hpp"
#include "../core/database/write_status.hpp"
#include "../core/tools/script.hpp"
#include "../core/settings.hpp"
#include "settings_manager.hpp" // neroshop::Script::get_table_string
#include "../core/tools/filesystem.hpp"
#include "../core/tools/logger.hpp"
#include "../core/market/category.hpp"
#include "../core/market/order_seal.hpp"
#include "../core/tools/string.hpp"
#include "../core/tools/timestamp.hpp"
#include "../core/crypto/rsa.hpp"
#include "enum_wrapper.hpp"
#include "../core/protocol/p2p/file_piece_hasher.hpp"
#include "../core/market/location.hpp"
#include "currency_rate_provider.hpp"
#include "../core/protocol/rpc/protobuf.hpp"
#include "../core/protocol/transport/put_result.hpp"
#include <climits>
#include <cstdio>
#include <fstream>
#include <sstream>

#include <future>
#include <thread>

namespace neroshop_filesystem = neroshop::filesystem;

neroshop::Backend::Backend(QObject *parent) : QObject(parent) {}

neroshop::Backend::~Backend() {
    #ifdef NEROSHOP_DEBUG
    std::cout << "backend deleted\n";
    #endif
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QString neroshop::Backend::urlToLocalFile(const QUrl &url) const
{
    return url.toLocalFile();
}
//----------------------------------------------------------------
void neroshop::Backend::copyTextToClipboard(const QString& text) {
    QClipboard * clipboard = QGuiApplication::clipboard();
    clipboard->setText(text);
    std::cout << "Copied text to clipboard\n";
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QString neroshop::Backend::imageToBase64(const QImage& image) {
    QByteArray byteArray;
    QBuffer buffer(&byteArray);
    buffer.open(QIODevice::WriteOnly);
    image.save(&buffer, "PNG"); // You can choose a different format if needed
    return QString::fromLatin1(byteArray.toBase64().data());
}
//----------------------------------------------------------------
QImage neroshop::Backend::base64ToImage(const QString& base64Data) {
    QByteArray byteArray = QByteArray::fromBase64(base64Data.toLatin1());
    QImageReader reader(byteArray);
    reader.setAutoTransform(true);
    const QImage image = reader.read();
    return image;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
bool neroshop::Backend::isSupportedImageDimension(int width, int height) {
    // App will crash if images are the following dimensions or larger: 1700×1700, 1800×1800, 1920×1440, 1920x1920, 2048x2048
    // Image dimensions that have been tested and won't crash the app: 1200x1200, 1920x1080, 1920x1200, 1200×1920, 1920×1280, 1280×1920, 1280×1280, 1440×1440, 1500×1500, 1600×1600
    if(width <= 0 || height <= 0) return false;
    int maxWidth = 1920;
    int maxHeight = 1280;
    int maxDimensionsRange = 1600; // Support images with dimensions up to the ranges [1600, 1600] since they won't crash the app

    // If the image size does not exceed the dimensions range
    if ((width <= maxWidth && height <= maxHeight) ||
        (height <= maxWidth && width <= maxHeight) ||
        (width <= maxDimensionsRange && height <= maxDimensionsRange)) {
        return true;
    }
    return false;
}
//----------------------------------------------------------------
bool neroshop::Backend::isSupportedImageSizeBytes(qint64 sizeBytes) {
    return sizeBytes > 0 && sizeBytes <= static_cast<qint64>(NEROSHOP_MAX_IMAGE_SIZE);
}
//----------------------------------------------------------------
QVariantMap neroshop::Backend::imageFileInfo(const QString& fileName) {
    const QFileInfo file(fileName);
    const qint64 size = file.size();
    if(!file.isFile() || size <= 0) return {{"error", tr("Couldn't read the image file.")}};
    if(!isSupportedImageSizeBytes(size)) return {{"error", tr("Image size must not exceed 2 MB.")}};
    QImageReader reader(fileName);
    const QSize dimensions = reader.size();
    if(!dimensions.isValid()) return {{"error", tr("Couldn't read the image dimensions.")}};
    if(!isSupportedImageDimension(dimensions.width(), dimensions.height())) {
        return {{"error", tr("Image dimensions must not exceed 1920x1280, 1280x1920, or 1600x1600.")}};
    }
    return {{"size", size}, {"width", dimensions.width()}, {"height", dimensions.height()}};
}
//----------------------------------------------------------------
//----------------------------------------------------------------
double neroshop::Backend::weightToKg(double amount, const QString& unit_name) const {
    return neroshop::Converter::to_kg(amount, unit_name.toStdString());
}

double neroshop::Backend::lgToKg(double amount) const {
    return neroshop::Converter::lb_to_kg(amount);
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QStringList neroshop::Backend::getCurrencyList() const
{
    QStringList currency_list;
    for (const auto& [key, value] : neroshop::CurrencyMap) {
        currency_list << QString::fromStdString(key);
    }
    return currency_list;
}
//----------------------------------------------------------------
int neroshop::Backend::getCurrencyDecimals(const QString& currency) const {
    auto map_key = currency.toUpper().toStdString();
    // Check if key exists in std::map
    if(neroshop::CurrencyMap.count(map_key) > 0) {
        auto map_value = neroshop::CurrencyMap.at(map_key);
        int decimal_places = std::get<2>(map_value);
        return decimal_places;
    }
    return 2;
}
//----------------------------------------------------------------
QString neroshop::Backend::getCurrencySign(const QString& currency) const {
    return QString::fromStdString(neroshop::Converter::get_currency_sign(currency.toStdString()));
}
//----------------------------------------------------------------
bool neroshop::Backend::isSupportedCurrency(const QString& currency) const {
    return neroshop::Converter::is_supported_currency(currency.toStdString());
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QStringList neroshop::Backend::getCountriesList() const {
    QStringList countries;
    for (const auto& country : locations) {
        countries.append(QString::fromStdString(country.first));
    }
    return countries;
}
//----------------------------------------------------------------
QStringList neroshop::Backend::getRegionsList(const QString& country) const {
    QStringList regions;
    auto country_it = locations.find(country.toStdString());
    if (country_it != locations.end()) {
        for (const auto& region : country_it->second) {
            regions.append(QString::fromStdString(region.first));
        }
    }
    return regions;
}
//----------------------------------------------------------------
QStringList neroshop::Backend::getCitiesList(const QString& country, const QString& region) const {
    QStringList cities;
    auto country_it = locations.find(country.toStdString());
    if (country_it != locations.end()) {
        auto region_it = country_it->second.find(region.toStdString());
        if (region_it != country_it->second.end()) {
            // Add cities in the specified region to the QStringList
            for (const auto& city : region_it->second) {
                cities.append(QString::fromStdString(city.name));
            }
        }
    }
    return cities;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QString neroshop::Backend::getDurationFromNow(const QString& timestamp) const {
    return QString::fromStdString(neroshop::timestamp::get_duration_from_now(timestamp.toStdString()));
}
//----------------------------------------------------------------
//----------------------------------------------------------------
//----------------------------------------------------------------
void neroshop::Backend::initializeDatabase() {
    db::Sqlite3 * database = neroshop::get_client_database();
    db::WriteStatus writes;
    auto run = [&](const char* sql) {
        if (writes.code == SQLITE_OK) database->execute(sql);
    };
    run("BEGIN;");
    
    // favorites (wishlists)
    if(!database->table_exists("favorites")) {
        run("CREATE TABLE favorites("
        "user_id TEXT, "
        "listing_key TEXT, "
        "UNIQUE(user_id, listing_key)"
        ");");
    }    
    
    // cart
    if(!database->table_exists("cart")) {
        run("CREATE TABLE cart(uuid TEXT NOT NULL PRIMARY KEY, "
        "user_id TEXT"
        ");");
        // cart_items
        run("CREATE TABLE cart_item(id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "
        "cart_id TEXT REFERENCES cart(uuid) ON DELETE CASCADE"
        ");");
        run("ALTER TABLE cart_item ADD COLUMN listing_key TEXT;");
        run("ALTER TABLE cart_item ADD COLUMN quantity INTEGER;");
        run("ALTER TABLE cart_item ADD COLUMN seller_id TEXT;");
        run("CREATE UNIQUE INDEX index_cart_item ON cart_item (cart_id, listing_key);"); // cart_id and listing_key duo MUST be unique for each row
    }
    
    //-------------------------
    run("COMMIT;");
    if (writes.code != SQLITE_OK) {
        if (!sqlite3_get_autocommit(database->get_handle())) database->execute("ROLLBACK;");
        throw std::runtime_error(sqlite3_errstr(writes.code));
    }
}
//----------------------------------------------------------------
std::string neroshop::Backend::getDatabaseHash() {
    // Get contents from data.sqlite3 file
    std::ifstream rfile (std::string("data.sqlite3").c_str(), std::ios::binary);
    std::stringstream db_content;
    db_content << rfile.rdbuf(); // dump file contents
    rfile.close();
    // Get SHA256sum of data.sqlite3 contents
    std::string sha256sum = neroshop::crypto::sha256(db_content.str());
    std::cout << "sha256sum (data.sqlite3): " << sha256sum << std::endl;
    return sha256sum; // database may have to be closed first in order to get the accurate hash
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QVariantList neroshop::Backend::getCategoryList(bool sort_alphabetically) const {
    QVariantList category_list;
    
    std::vector<Category> categories = predefined_categories; // Make a copy
    
    if (sort_alphabetically) {
        std::sort(categories.begin(), categories.end(), [](const Category& a, const Category& b) {
            return a.name < b.name;
        });
    }
    
    for (const auto& category : categories) {
        QVariantMap category_object;
        category_object.insert("id", category.id);
        category_object.insert("name", QString::fromStdString(category.name));
        category_object.insert("description", QString::fromStdString(category.description));
        category_object.insert("thumbnail", QString::fromStdString(category.thumbnail));
        category_list.append(category_object);
    }

    return category_list;
}

//----------------------------------------------------------------
QVariantList neroshop::Backend::getSubCategoryList(int category_id, bool sort_alphabetically) const {
    QVariantList subcategory_list;
    
    std::vector<Subcategory> subcategories = get_subcategories_by_category_id(category_id);
    
    if (sort_alphabetically) {
        std::sort(subcategories.begin(), subcategories.end(), [](const Subcategory& a, const Subcategory& b) {
            return a.name < b.name;
        });
    }
    
    for (const Subcategory& subcategory : subcategories) {
        QVariantMap subcategory_obj;
        subcategory_obj.insert("id", subcategory.id);
        subcategory_obj.insert("name", QString::fromStdString(subcategory.name));
        subcategory_obj.insert("description", QString::fromStdString(subcategory.description));
        subcategory_obj.insert("thumbnail", QString::fromStdString(subcategory.thumbnail));
        subcategory_obj.insert("category_id", subcategory.category_id);
        
        subcategory_list.append(subcategory_obj);
    }
    
    return subcategory_list;
}
//----------------------------------------------------------------
int neroshop::Backend::getCategoryIdByName(const QString& category_name) const {
    return get_category_id_by_name(category_name.toStdString());
}
//----------------------------------------------------------------
int neroshop::Backend::getSubCategoryIdByName(const QString& subcategory_name) const {
    return get_subcategory_id_by_name(subcategory_name.toStdString());
}
//----------------------------------------------------------------
int neroshop::Backend::getCategoryProductCount(int category_id) const {
    db::Sqlite3 * database = neroshop::get_database();

    const std::string category = get_category_name_by_id(category_id);
    // Predefined names have words to search for. An unknown ID maps to the empty string.
    if(category.empty() || category.find('"') != std::string::npos) {
        return database->get_integer_params(
            "SELECT COUNT(*) FROM (SELECT DISTINCT search_term, key FROM mappings WHERE search_term = ?)", { category });
    }

    // MATCH narrows the scan. Keep equality since the index folds case and stems words.
    return database->get_integer_params(
        "SELECT COUNT(*) FROM (SELECT DISTINCT search_term, key FROM mappings "
        "WHERE search_term MATCH ?2 AND search_term = ?1)", { category, '"' + category + '"' });
}
//----------------------------------------------------------------
bool neroshop::Backend::hasSubCategory(int category_id) const {
    std::vector<Subcategory> subcategories = get_subcategories_by_category_id(category_id);
    return (!subcategories.empty());
}
//----------------------------------------------------------------
//----------------------------------------------------------------
bool neroshop::Backend::saveAvatarImage(const QString& fileName, const QString& userAccountKey) {
    std::string config_path = neroshop::get_default_config_path();
    std::string data_folder = config_path + "/" + NEROSHOP_DATA_FOLDER_NAME;
    std::string avatars_folder = data_folder + "/" + NEROSHOP_AVATAR_FOLDER_NAME;
    //----------------------------------------
    if(imageFileInfo(fileName).contains("error")) return false;
    // datastore/avatars/<account_key>
    std::string key_folder = avatars_folder + "/" + userAccountKey.toStdString();
    if (!neroshop_filesystem::is_directory(key_folder)) {
        if (!neroshop_filesystem::make_directory(key_folder)) {
            neroshop::log_error("Failed to create folder \"" + key_folder + "\" (ᵕ人ᵕ)!");
            return false;
        }
        neroshop::log_info("\033[1;97;49mcreated path \"" + key_folder + "\"");
    }
    //----------------------------------------
    // Generate the final destination path
    const std::string destinationPath = key_folder + "/" + image_cache_name(fileName.toStdString());
    return QFile::copy(fileName, QString::fromStdString(destinationPath));
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QString neroshop::Backend::prepareProductImage(const QUrl& file, int id) {
    const QString token = QUuid::createUuid().toString();
    auto watcher = new QFutureWatcher<QVariantMap>(this);
    connect(watcher, &QFutureWatcher<QVariantMap>::finished, this, [this, watcher, token] {
        watcher->deleteLater();
        emit productImageReady(token, watcher->result());
    });
    watcher->setFuture(QtConcurrent::run([path = file.toLocalFile(), id] {
        return photos::prepare(path, id);
    }));
    return token;
}

void neroshop::Backend::saveProductImages(const QList<QVariantMap>& images, const QString& listingKey) {
    const auto root = QString::fromStdString(get_default_database_path() + "/" + NEROSHOP_CATALOG_FOLDER_NAME);
    auto watcher = new QFutureWatcher<bool>(this);
    connect(watcher, &QFutureWatcher<bool>::finished, this, [this, watcher] {
        watcher->deleteLater();
        if (!watcher->result()) emit productImageSaveFailed();
    });
    watcher->setFuture(QtConcurrent::run([root, images, listingKey] {
        return photos::store(root, listingKey, images);
    }));
}

QVariantMap neroshop::Backend::uploadImageToObject(const QString& fileName, int imageId) {
    QVariantMap image = imageFileInfo(fileName);
    if(image.contains("error")) return image;
    const qint64 size = image.value("size").toLongLong();

    size_t piece_size = 16384; // each file piece will be 16 KB
    const size_t MEGABYTE = (NEROSHOP_MAX_IMAGE_SIZE / 2);
    if(size >= NEROSHOP_MAX_IMAGE_SIZE) { piece_size = MEGABYTE; } // If image is 2 MB or more, piece length = 1 MB
    else if(size >= MEGABYTE) { piece_size = 524288; } // If image is up to 1 MB, piece_size = 512 KB
    else if(size >= 524288) { piece_size = 262144; } // If image is up to 512 KB, piece_size = 256 KB
    else if(size >= 262144) { piece_size = 131072; } // If image is up to 256 KB, piece_size = 128 KB
    else if(size >= 131072) { piece_size = 65536; } // If image is is up to 128 KB, piece_size = 64 KB
    else if(size >= 65536) { piece_size = 32768; } // If image is is up to 64 KB, piece_size = 32 KB
    else if(size >= 32768) { piece_size = 16384; } // If image is is up to 32 KB, piece_size = 16 KB
    
    // Hash image file pieces
    neroshop::FilePieceHasher hasher(piece_size);
    std::vector<neroshop::FilePiece> file_pieces = hasher.hash_file(fileName.toStdString());
    if(file_pieces.empty()) {
        std::cerr << "Product upload image is either empty or failed to load\n";
        return {};
    }
    
    size_t file_size = 0;
    QStringList piecesList;
    for(const auto& piece : file_pieces) {
        file_size += piece.bytes;
        piecesList.append(QString::fromStdString(piece.hash));
    }
    if(file_size != static_cast<size_t>(size)) return {{"error", tr("The image changed. Please select it again.")}};
    image["name"] = QString::fromStdString(image_cache_name(fileName.toStdString()));
    image["id"] = imageId;
    image["source"] = fileName;
    image["piece_size"] = QVariant::fromValue(static_cast<qint64>(piece_size));
    image["pieces"] = piecesList;
    return image;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
int neroshop::Backend::getProductStarCount(const QVariantList& product_ratings) {
    // Get total number of star ratings for a specific product
    return product_ratings.size();
}
//----------------------------------------------------------------
int neroshop::Backend::getProductStarCount(const QString& product_id) {    
    QVariantList product_ratings = getProductRatings(product_id);
    return getProductStarCount(product_ratings);
}
//----------------------------------------------------------------
int neroshop::Backend::getProductStarCount(const QVariantList& product_ratings, int star_number) {
    // Get total number of N star ratings for a specific product
    if(star_number > 5) star_number = 5;
    if(star_number < 1) star_number = 1;
    int star_count = 0;
    for (const QVariant& variant : product_ratings) {
        QVariantMap rating_obj = variant.toMap();
        int rating_stars = rating_obj["stars"].toInt();
        if (rating_stars == star_number) {
            star_count++;
        }
    }
    return star_count;
}
//----------------------------------------------------------------
int neroshop::Backend::getProductStarCount(const QString& product_id, int star_number) {
    QVariantList product_ratings = getProductRatings(product_id);
    return getProductStarCount(product_id, star_number);
}
//----------------------------------------------------------------
float neroshop::Backend::getProductAverageStars(const QVariantList& product_ratings) {
    // Get number of star ratings for a specific product
    int total_star_ratings = product_ratings.size();
    if(total_star_ratings == 0) return 0.0f;
    // Get number of 1, 2, 3, 4, and 5 star_ratings
    int one_star_count = 0, two_star_count = 0, three_star_count = 0, four_star_count = 0, five_star_count = 0;
    for (const QVariant& variant : product_ratings) {
        QVariantMap rating_obj = variant.toMap();
        int rating_stars = rating_obj["stars"].toInt();
        if (rating_stars == 1) {
            one_star_count++;
        } else if (rating_stars == 2) {
            two_star_count++;
        } else if (rating_stars == 3) {
            three_star_count++;
        } else if (rating_stars == 4) {
            four_star_count++;
        } else if (rating_stars == 5) {
            five_star_count++;
        }
    }
    // Now calculate the average stars 
    float average_stars = (
        (1 * static_cast<float>(one_star_count)) + 
        (2 * static_cast<float>(two_star_count)) + 
        (3 * static_cast<float>(three_star_count)) + 
        (4 * static_cast<float>(four_star_count)) + 
        (5 * static_cast<float>(five_star_count))) / total_star_ratings;
    return average_stars;
}
//----------------------------------------------------------------
float neroshop::Backend::getProductAverageStars(const QString& product_id) {
    QVariantList product_ratings = getProductRatings(product_id);
    return getProductAverageStars(product_ratings);
}
//----------------------------------------------------------------
QVariantList neroshop::Backend::getProductRatings(const QString& product_id) {
    //----------------------------------
    std::string command = "SELECT DISTINCT key FROM mappings WHERE search_term = $1 AND content = 'product_rating'";
    db::Sqlite3 * database = neroshop::get_database();
    sqlite3_stmt * stmt = nullptr;
    // Prepare (compile) statement
    if(sqlite3_prepare_v2(database->get_handle(), command.c_str(), -1, &stmt, nullptr) != SQLITE_OK) {
        neroshop::log_error("sqlite3_prepare_v2: " + std::string(sqlite3_errmsg(database->get_handle())));
        return {};
    }
    // Bind value to parameter arguments
    QByteArray productIdByteArray = product_id.toUtf8();
    if(sqlite3_bind_text(stmt, 1, productIdByteArray.constData(), productIdByteArray.length(), SQLITE_STATIC) != SQLITE_OK) {
        neroshop::log_error("sqlite3_bind_text: " + std::string(sqlite3_errmsg(database->get_handle())));
        sqlite3_finalize(stmt);
        return {};
    }
    //----------------------------------
    DhtScan scan;
    QVariantList product_ratings;
    // Get all table values row by row
    while(sqlite3_step(stmt) == SQLITE_ROW) {
        for(int i = 0; i < sqlite3_column_count(stmt); i++) { 
            QVariantMap product_rating_obj; // Create object for each key (row)
            
            std::string column_value = (sqlite3_column_text(stmt, i) == nullptr) ? "NULL" : reinterpret_cast<const char *>(sqlite3_column_text(stmt, i));//std::cout << column_value  << " (" << i << ")" << std::endl;
            if(column_value == "NULL") continue; // Skip invalid columns
            QString key = QString::fromStdString(column_value);//std::cout << key.toStdString() << "\n";
            
            // Get the value of the corresponding key from the DHT
            std::string value;
            if (!scan.get(key.toStdString(), value)) continue;
            {
                try {
                    nlohmann::json value_obj = nlohmann::json::parse(value);
                    if (!value_obj.is_object()) continue;
                    std::string metadata = value_obj["metadata"].get<std::string>();
                    if (metadata != "product_rating") { std::cerr << "Invalid metadata. \"product_rating\" expected, got \"" << metadata << "\" instead\n"; continue; }
                    product_rating_obj.insert("key", key);
                    product_rating_obj.insert("rater_id", QString::fromStdString(value_obj["rater_id"].get<std::string>()));
                    product_rating_obj.insert("comments", QString::fromStdString(value_obj["comments"].get<std::string>()));
                    product_rating_obj.insert("signature", QString::fromStdString(value_obj["signature"].get<std::string>()));
                    product_rating_obj.insert("stars", value_obj["stars"].get<int>());
                    if(value_obj.contains("expiration_date") && value_obj["expiration_date"].is_string()) {
                        product_rating_obj.insert("expiration_date", QString::fromStdString(value_obj["expiration_date"].get<std::string>()));
                    }
                } catch (const nlohmann::json::exception& e) {
                    std::cerr << "Failed to parse JSON value: " << e.what() << std::endl;
                    continue;
                }
            }
            
            if(product_rating_obj.isEmpty()) continue; // the answer had no value
            product_ratings.append(product_rating_obj);
        }
    }
    //----------------------------------
    sqlite3_finalize(stmt);
    
    return product_ratings;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
int neroshop::Backend::getSellerGoodRatings(const QVariantList& seller_ratings) {
    int good_ratings_count = 0;
    // Get seller's good (positive) ratings
    for (const QVariant& variant : seller_ratings) {
        QVariantMap rating_obj = variant.toMap();
        int rating_score = rating_obj["score"].toInt();
        if(rating_score == 1) {
            good_ratings_count++;
        }
    }
    return good_ratings_count;
}
//----------------------------------------------------------------
int neroshop::Backend::getSellerBadRatings(const QVariantList& seller_ratings) {
    int bad_ratings_count = 0;
    // Get seller's bad (negative) ratings
    for (const QVariant& variant : seller_ratings) {
        QVariantMap rating_obj = variant.toMap();
        int rating_score = rating_obj["score"].toInt();
        if(rating_score == 0) {
            bad_ratings_count++;
        }
    }    
    return bad_ratings_count;
}
//----------------------------------------------------------------
int neroshop::Backend::getSellerRatingsCount(const QVariantList& seller_ratings) {
    return seller_ratings.size();
}
//----------------------------------------------------------------
int neroshop::Backend::getSellerReputation(const QVariantList& seller_ratings) {
    int good_ratings_count = 0, bad_ratings_count = 0;
    int ratings_count = seller_ratings.size();
    if(ratings_count <= 0) return 0; // seller has not yet been rated so his or her reputation will be 0%
    // Get seller's good (positive) ratings
    for (const QVariant& variant : seller_ratings) {
        QVariantMap rating_obj = variant.toMap();
        int rating_score = rating_obj["score"].toInt();
        if(rating_score == 1) {
            good_ratings_count++;
        }
    }
    // Calculate seller reputation
    double reputation = (good_ratings_count / static_cast<double>(ratings_count)) * 100;
    return static_cast<int>(reputation); // convert reputation to an integer (for easier readability)
}
//----------------------------------------------------------------
QString neroshop::Backend::getDisplayNameByUserId(const QString& user_id) {
    db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    // Addresses and account keys are single tokens. Keep the exact checks because
    // the index folds case, and take the first matching row as before.
    const auto isToken = [](const std::string& value) {
        return !value.empty() && value.size() <= 128 &&
            value.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ") == std::string::npos;
    };

    const std::string id = user_id.toStdString();
    const std::string key = isToken(id)
        ? database->get_text_params("SELECT key FROM mappings WHERE search_term MATCH ?2 "
            "AND search_term = ?1 AND content = 'user' ORDER BY rowid LIMIT 1", { id, '"' + id + '"' })
        : database->get_text_params("SELECT key FROM mappings WHERE search_term = ?1 AND content = 'user' LIMIT 1", { id });
    if(key.empty()) return user_id;

    const std::string display_name = isToken(key)
        ? database->get_text_params("SELECT search_term FROM mappings WHERE key MATCH ?2 AND key = ?1 "
            "AND LENGTH(search_term) <= 30 AND content = 'user' ORDER BY rowid LIMIT 1", { key, '"' + key + '"' })
        : database->get_text_params("SELECT search_term FROM mappings WHERE key = ?1 "
            "AND LENGTH(search_term) <= 30 AND content = 'user'", { key });
    return display_name.empty() ? user_id : QString::fromStdString(display_name);
}

QString neroshop::Backend::getKeyByUserId(const QString& user_id) { // not currently in use
    db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    std::string key = database->get_text_params("SELECT key FROM mappings WHERE search_term = $1 AND content = 'user' LIMIT 1;", { user_id.toStdString() });
    return QString::fromStdString(key);
}
//----------------------------------------------------------------
int neroshop::Backend::getAccountAge(const QVariantMap& userMap) {
    return timestamp::age_in_days(userMap.value("created_at").toString().toStdString());
}
//----------------------------------------------------------------
//----------------------------------------------------------------
int neroshop::Backend::getCartMaximumItems() {
    return neroshop::Cart::get_max_items();
}
//----------------------------------------------------------------
int neroshop::Backend::getCartMaximumQuantity() {
    return neroshop::Cart::get_max_quantity();
}
//----------------------------------------------------------------
// not really used at the moment
int neroshop::Backend::getStockAvailable(const QString& product_id) {
    Client * client = Client::get_main_client();

    db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    std::string key = database->get_text_params("SELECT key FROM mappings WHERE search_term = $1 AND content = 'listing'", { product_id.toStdString() });
    if(key.empty()) return 0;
    
    // Get the value of the corresponding key from the DHT
    std::string value;
    if (!get_dht_value(*client, key, value)) return 0;
    auto value_obj = nlohmann::json::parse(value, nullptr, false);
    if (!value_obj.is_object() || value_obj["metadata"] != "listing" ||
        !value_obj["quantity"].is_number_integer()) return 0;
    return value_obj["quantity"].get<int>();
}
//----------------------------------------------------------------
//----------------------------------------------------------------
bool neroshop::Backend::hasNsfwTag(const QVariantMap& listing) {
    if (!listing.contains("product_tags")) {
        // no tags for this listing, return false
        return false;
    }
    
    QStringList tagsList = listing["product_tags"].toStringList();
    if (tagsList.contains("nsfw", Qt::CaseInsensitive)) { // using Qt::CaseInsensitive means it matches "nsfw", "NSFW", "Nsfw", etc.
        return true;
    }
    
    return false;
}

//----------------------------------------------------------------

bool neroshop::Backend::isIllicitItem(const QVariantMap& listing_obj) {
    std::string category_name = predefined_categories[25].name;
    
    if (!listing_obj.contains("product_categories")) {
        std::cerr << "No product categories found\n";
        return false;
    }
    
    QStringList product_categories = listing_obj["product_categories"].toStringList();
    if(product_categories.contains(QString::fromStdString(category_name))) {
        std::cout << listing_obj["product_name"].toString().toStdString() << " contains illicit content so it has been excluded from listings" << "\n";
        return true;
    }
    return false;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
void neroshop::Backend::createOrder(UserManager * user_manager, const QString& shipping_address) {
    user_manager->createOrder(shipping_address);
}

//----------------------------------------------------------------
//----------------------------------------------------------------

// Todo: use QProcess to check if monero daemon is running
bool neroshop::Backend::isWalletDaemonRunning() const {
    /*int monerod = Process::get_process_by_name("monerod");
    if(monerod == -1) { return false; }
    std::cout << "\033[1;90;49m" << "monerod is running (ID:" << monerod << ")\033[0m" << std::endl; 
    return true;*/
    
    #ifdef Q_OS_WIN
    return device::is_process_running(L"monerod.exe");
    #else
    QString program = "monerod";
    QProcess process;
    process.start("pgrep", QStringList() << program); // specific to Linux-based systems
    process.waitForFinished();

    if(process.exitCode() == 0) std::cout << "\033[1;90;49m" << program.toStdString() << " was already running in the background\033[0m" << std::endl;
    return process.exitCode() == 0;
    #endif
}
//----------------------------------------------------------------
//----------------------------------------------------------------
// TODO: replace function return type with enum
QVariantList neroshop::Backend::validateDisplayName(const QString& display_name) const {
    // username (will appear only in lower-case letters within the app)
    std::string username = display_name.toStdString();
    // Empty display names are acceptable
    if(display_name.isEmpty()) return { true, "" };

    if(!neroshop::string_tools::is_valid_username(username)) {
        std::string default_message = "Invalid username: " + username;
        neroshop::log_error(default_message);
        if (username.length() < NEROSHOP_MIN_USERNAME_LENGTH) {
            std::string message = std::string("Display name must be at least " + std::to_string(NEROSHOP_MIN_USERNAME_LENGTH) + " characters in length");
            return { false, QString::fromStdString(message) };
        }
        if (username.length() > NEROSHOP_MAX_USERNAME_LENGTH) {
            std::string message = std::string("Display name cannot exceed " + std::to_string(NEROSHOP_MAX_USERNAME_LENGTH) + " characters in length");
            return { false, QString::fromStdString(message) };
        }
        if (std::regex_search(username, std::regex("\\s"))) {
            std::string message = "Display name cannot contain spaces\n";
            return { false, QString::fromStdString(message) };
        }
        if (!std::regex_search(username, std::regex("^[a-zA-Z]"))) {
            std::string message = "Display name must begin with a letter (cannot start with a symbol or number)";
            return { false, QString::fromStdString(message) };
        }
        if (!std::regex_search(username, std::regex("[a-zA-Z0-9]$"))) {
            std::string message = "Display name must end with a letter or number (cannot end with a symbol)";
            return { false, QString::fromStdString(message) };
        }
        if (std::regex_search(username, std::regex("[^a-zA-Z0-9._-]"))) {
            std::string message = "Display name contains invalid symbol(s) (only '.', '_', and '-' are allowed in between the display name)";
            return { false, QString::fromStdString(message) };
        }
        
        return { false, QString::fromStdString(default_message) };
    }

    return { true, "" };
}
//----------------------------------------------------------------
static std::string read_account_key(const std::string& path) {
    std::ifstream file(path);
    std::ostringstream data;
    if(!file || !(data << file.rdbuf())) return {};
    return data.str();
}

static bool account_keys_match(const std::string& public_key, const std::string& private_key) {
    if(public_key.empty() || private_key.empty() || public_key.size() > INT_MAX || private_key.size() > INT_MAX)
        return false;
    using Buffer = std::unique_ptr<BIO, decltype(&BIO_free)>;
    using Key = std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)>;
    Buffer pub(BIO_new_mem_buf(public_key.data(), static_cast<int>(public_key.size())), BIO_free);
    Buffer priv(BIO_new_mem_buf(private_key.data(), static_cast<int>(private_key.size())), BIO_free);
    if(!pub || !priv) return false;
    // Never prompt for a PEM passphrase on the GUI thread.
    auto no_password = [](char*, int, int, void*) { return -1; };
    Key public_part(PEM_read_bio_PUBKEY(pub.get(), nullptr, no_password, nullptr), EVP_PKEY_free);
    Key private_part(PEM_read_bio_PrivateKey(priv.get(), nullptr, no_password, nullptr), EVP_PKEY_free);
    if(!public_part || !private_part || EVP_PKEY_base_id(public_part.get()) != EVP_PKEY_RSA) return false;
#if OPENSSL_VERSION_NUMBER >= 0x30000000L
    if(EVP_PKEY_eq(public_part.get(), private_part.get()) != 1) return false;
#else
    if(EVP_PKEY_cmp(public_part.get(), private_part.get()) != 1) return false;
#endif
    std::unique_ptr<EVP_PKEY_CTX, decltype(&EVP_PKEY_CTX_free)> ctx(
        EVP_PKEY_CTX_new(private_part.get(), nullptr), EVP_PKEY_CTX_free);
    return ctx && EVP_PKEY_check(ctx.get()) == 1;
}

static bool create_account_key(const std::string& path, const std::string& key) {
    // Another registration may have created the file while we generated the pair.
    auto* file = std::fopen(path.c_str(), "wbx");
    if(!file) return false;
    const bool written = std::fwrite(key.data(), 1, key.size(), file) == key.size();
    return std::fclose(file) == 0 && written;
}

// TODO: replace function return type with enum
QVariantList neroshop::Backend::registerUser(WalletManager* wallet_manager, const QString& display_name, UserManager * user_manager, const QVariantMap& avatarMap) {
    // Make sure daemon is connected first
    if(!DaemonManager::isDaemonServerBound()) {
        return { false, "Please wait for the local daemon IPC server to connect first" };
    }
    //---------------------------------------------
    db::Sqlite3 * database = neroshop::get_client_database();
    if(!database) return { false, "Local database unavailable" };
    //---------------------------------------------
    // Validate display name
    auto name_validation_result = validateDisplayName(display_name);
    if(!name_validation_result[0].toBool()) {
        bool boolean_result = name_validation_result[0].toBool();
        QString message_result = name_validation_result[1].toString();
        return { boolean_result, message_result };
    }
    //---------------------------------------------
    // Get wallet primary address and check its validity
    std::string primary_address = wallet_manager->getPrimaryAddress().toStdString();//neroshop::log_info("Primary address: \033[1;33m" + primary_address + "\033[1;37m\n");
    if(!wallet_manager->getWallet()->is_valid_address(primary_address)) {
        return { false, "Invalid monero address" };
    }
    //---------------------------------------------
    // Generate RSA keys only once, even if the previous put timed out.
    Client * client = Client::get_main_client();
    if(!client->is_connected()) return { false, "Not connected to local daemon IPC server" };
    if(user_manager->isUserLogged()) return { false, "Already signed in" };
    const std::string base = neroshop::get_default_keys_path() + "/" + primary_address;
    std::string public_key, private_key;
    std::error_code error;
    const auto pub = std::filesystem::symlink_status(base + ".pub", error);
    const auto priv = std::filesystem::symlink_status(base + ".key", error);
    if(pub.type() != std::filesystem::file_type::not_found || priv.type() != std::filesystem::file_type::not_found) {
        if(std::filesystem::is_regular_file(base + ".pub", error) && std::filesystem::is_regular_file(base + ".key", error)) {
            public_key = read_account_key(base + ".pub");
            private_key = read_account_key(base + ".key");
        }
        if(!account_keys_match(public_key, private_key))
            return { false, "Restore both account key files from the same RSA key pair before registering" };
    } else {
        std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)> pkey(neroshop::crypto::rsa_generate_keys_get(), EVP_PKEY_free);
        if(!pkey) return { false, "Failed to generate RSA key pair" };
        public_key = neroshop::crypto::rsa_get_public_key(pkey.get());
        private_key = neroshop::crypto::rsa_get_private_key(pkey.get());
        if(public_key.empty() || private_key.empty() ||
           !create_account_key(base + ".pub", public_key) || !create_account_key(base + ".key", private_key)) {
            return { false, "Failed to save RSA key pair" };
        }
    }
    std::unique_ptr<neroshop::User> seller(neroshop::Seller::on_login(*wallet_manager->getWallet()));
    if(!seller) return { false, "user is NULL" };
    seller->set_name(display_name.toStdString());
    seller->set_public_key(public_key);
    seller->set_private_key(private_key);
    if(!avatarMap.isEmpty()) {
        Image image;
        std::vector<std::string> pieces;
        std::vector<unsigned char> data;
        
        if(avatarMap.contains("name")) image.name = avatarMap.value("name").toString().toStdString();
        if(avatarMap.contains("size")) image.size = avatarMap.value("size").toInt();
        if(avatarMap.contains("id")) image.id = avatarMap.value("id").toInt();
        if(avatarMap.contains("source")) image.source = avatarMap.value("source").toString().toStdString();
        if(avatarMap.contains("pieces") && avatarMap.value("pieces").canConvert<QStringList>()) {
            QStringList piecesList = avatarMap.value("pieces").toStringList();
            for(const QString& pieceHashStr : piecesList) {
                pieces.push_back(pieceHashStr.toStdString());
            }
            image.pieces = pieces;
        }
        if(avatarMap.contains("piece_size")) image.piece_size = avatarMap.value("piece_size").toInt();
        if(avatarMap.contains("data") && avatarMap.value("data").canConvert<QByteArray>()) {
            QByteArray imageData = avatarMap.value("data").toByteArray();
            data.reserve(imageData.size());  // Reserve space to avoid reallocations
            for (int i = 0; i < imageData.size(); ++i) {
                data.push_back(static_cast<unsigned char>(imageData.at(i)));
            }
            image.data = data;
        }
        if(avatarMap.contains("width")) image.width = avatarMap.value("width").toInt();
        if(avatarMap.contains("height")) image.height = avatarMap.value("height").toInt();
    
        seller->avatar = std::make_unique<Image>(std::move(image));
    }
    //---------------------------------------------
    // Store login credentials in DHT
    auto data = Serializer::serialize(*seller);
    if (data.second.empty()) return { false, "Could not sign the account." };
    // Old versions ignore the additional signature
    nlohmann::json record = nlohmann::json::parse(data.second);
    if(!order_seal::sign_user_record(record, [&](const std::string& message) {
        return wallet_manager->getWallet()->sign_message(message, monero_message_signature_type::SIGN_WITH_SPEND_KEY);
    })) return { false, "Failed to sign the account" };
    std::string value = record.dump();
    std::string key = neroshop::crypto::sha3_256(value);
    
    // Send put and receive response
    std::vector<uint8_t> response;
    db::WriteStatus saved;
    client->put(key, value, response);
    if (saved.code != SQLITE_OK) {
        return { false, "Couldn't save your account locally. Check your disk space." };
    }
    if(!write_confirmed(response)) {
        return { false, "The daemon did not confirm saving the account. Check before registering again." };
    }
    if(seller->get_cart()->get_id().empty()) {
        QString cart_uuid = QUuid::createUuid().toString();
        cart_uuid = cart_uuid.remove("{").remove("}");
        if(database->execute_params("INSERT INTO cart (uuid, user_id) VALUES ($1, $2)", { cart_uuid.toStdString(), seller->get_id() }) != SQLITE_OK) {
            return { false, "Account saved, but the local cart could not be created. Sign in again." };
        }
        seller->get_cart()->set_id(cart_uuid.toStdString());
    }
    user_manager->stopEscrow();
    user_manager->_user = std::move(seller);
    emit user_manager->userChanged();
    emit user_manager->userLogged();
    // Display registration message
    neroshop::log_debug(((!display_name.isEmpty()) ? "Welcome to neroshop, " : "Welcome to neroshop") + display_name.toStdString());
    return { true, QString::fromStdString(key) };
}
//----------------------------------------------------------------
int neroshop::Backend::loginWithWalletFile(WalletManager* wallet_manager, const QString& path, const QString& password, UserManager * user_manager) { 
    db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    
    // Make sure daemon is connected first
    if(!DaemonManager::isDaemonServerBound()) {
        neroshop::log_error("Please wait for the local daemon IPC server to connect first");
        return static_cast<int>(EnumWrapper::LoginError::DaemonIsNotConnected);
    }    
    // Open wallet file
    std::packaged_task<int(void)> open_wallet_task([wallet_manager, path, password]() -> int {
        int wallet_error = wallet_manager->open(path, password);
        if(wallet_error != 0) {
            if(wallet_error == static_cast<int>(WalletError::WrongPassword))
                return static_cast<int>(EnumWrapper::LoginError::WrongPassword);
            if(wallet_error == static_cast<int>(WalletError::IsOpenedByAnotherProgram))
                return static_cast<int>(EnumWrapper::LoginError::WalletIsOpenedByAnotherProgram);
            if(wallet_error == static_cast<int>(WalletError::DoesNotExist))
                return static_cast<int>(EnumWrapper::LoginError::WalletDoesNotExist);
            if(wallet_error == static_cast<int>(WalletError::BadNetworkType))
                return static_cast<int>(EnumWrapper::LoginError::WalletBadNetworkType);
            if(wallet_error == static_cast<int>(WalletError::IsNotOpened))
                return static_cast<int>(EnumWrapper::LoginError::WalletIsNotOpened);
            if(wallet_error == static_cast<int>(WalletError::BadWalletType))
                return static_cast<int>(EnumWrapper::LoginError::WalletBadWalletType);    
        }
        return static_cast<int>(EnumWrapper::LoginError::Ok);
    });
    std::future<int> future_result = open_wallet_task.get_future();
    // move the task (function) to a separate thread to prevent blocking of the main thread
    std::thread worker(std::move(open_wallet_task));
    worker.detach(); // join may block but detach won't
    int login_error = future_result.get();
    if(login_error != 0) return login_error;
    // Get the primary address
    std::string primary_address = wallet_manager->getPrimaryAddress().toStdString();
    //----------------------------------------
    // Check database to see if user key (hash of primary address) exists
    bool user_found = database->get_integer_params("SELECT EXISTS(SELECT * FROM mappings WHERE search_term = ?1 AND content = 'user')", { primary_address });
    // If user key is not found in the database, then create one. This is like registering for an account
    if(!user_found) {
        // In reality, this function will return false if user key is not registered in the database
        neroshop::log_error("Account not found in database. Please try again or register");
        wallet_manager->close();
        return static_cast<int>(EnumWrapper::LoginError::UserNotFound);
    }
    // Get the account DHT key
    std::string user_key = database->get_text_params("SELECT key FROM mappings WHERE search_term = ?1 AND content = 'user'", { primary_address });
    const auto private_key = read_account_key(neroshop::get_default_keys_path() + "/" + primary_address + ".key");
    if(private_key.empty()) {
        wallet_manager->close();
        return static_cast<int>(EnumWrapper::LoginError::MissingPrivateKey);
    }
    // Save user information in memory
    std::string display_name = database->get_text_params("SELECT search_term FROM mappings WHERE key = ?1 AND LENGTH(search_term) <= 30 AND content = 'user'", { user_key });
    std::unique_ptr<neroshop::User> seller(neroshop::Seller::on_login(*wallet_manager->getWallet()));
    user_manager->stopEscrow(); // its thread uses the wallet of the last user
    user_manager->_user = std::move(seller);
    if(user_manager->getUser() == nullptr) {
        return static_cast<int>(EnumWrapper::LoginError::UserIsNullPointer);
    }
    //----------------------------------------
    // Load RSA keys from file
    std::string keys_path = neroshop::get_default_keys_path();
    std::string public_key_path = keys_path + "/" + (primary_address + ".pub");
    const auto public_key = read_account_key(public_key_path);
    if(!public_key.empty()) user_manager->_user->set_public_key(public_key);
    user_manager->_user->set_private_key(private_key); // Set RSA private key
    user_manager->_user->renew_account(user_key);
    //----------------------------------------
    emit user_manager->userChanged();
    emit user_manager->userLogged();
    // Display message
    neroshop::log_debug("Welcome back, user " + ((!display_name.empty()) ? (display_name + " (id: " + primary_address + ")") : primary_address));
    return static_cast<int>(EnumWrapper::LoginError::Ok);
}
//----------------------------------------------------------------
int neroshop::Backend::loginWithMnemonic(WalletManager* wallet_manager, const QString& mnemonic, unsigned int restore_height, UserManager * user_manager) {
    db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    
    // Make sure daemon is connected first
    if(!DaemonManager::isDaemonServerBound()) {
        neroshop::log_error("Please wait for the local daemon IPC server to connect first");
        return static_cast<int>(EnumWrapper::LoginError::DaemonIsNotConnected);
    }
    // Initialize monero wallet with existing wallet mnemonic
    std::packaged_task<int(void)> restore_wallet_task([wallet_manager, mnemonic, restore_height]() -> int {
        int wallet_error = wallet_manager->restoreFromSeed(mnemonic, restore_height);
        if(wallet_error != 0) {
            if(wallet_error == static_cast<int>(WalletError::IsOpenedByAnotherProgram))
                return static_cast<int>(EnumWrapper::LoginError::WalletIsOpenedByAnotherProgram);
            if(wallet_error == static_cast<int>(WalletError::InvalidMnemonic))
                return static_cast<int>(EnumWrapper::LoginError::WalletInvalidMnemonic);
            if(wallet_error == static_cast<int>(WalletError::BadNetworkType))
                return static_cast<int>(EnumWrapper::LoginError::WalletBadNetworkType);
            if(wallet_error == static_cast<int>(WalletError::IsNotOpened))
                return static_cast<int>(EnumWrapper::LoginError::WalletIsNotOpened);
            if(wallet_error == static_cast<int>(WalletError::BadWalletType))
                return static_cast<int>(EnumWrapper::LoginError::WalletBadWalletType);    
        }
        return static_cast<int>(EnumWrapper::LoginError::Ok);
    });
    std::future<int> future_result = restore_wallet_task.get_future();
    // move the task (function) to a separate thread to prevent blocking of the main thread
    std::thread worker(std::move(restore_wallet_task));
    worker.detach();
    int login_error = future_result.get();
    if(login_error != 0) return login_error;
    
    // Get the primary address
    std::string primary_address = wallet_manager->getPrimaryAddress().toStdString();
    // Check database to see if user key (hash of primary address) exists
    bool user_found = database->get_integer_params("SELECT EXISTS(SELECT * FROM mappings WHERE search_term = ?1 AND content = 'user')", { primary_address });
    // If user key is not found in the database, then create one. This is like registering for an account
    if(!user_found) {
        // In reality, this function will return false if user key is not registered in the database
        neroshop::log_error("user key not found in database. Please try again or register");
        wallet_manager->close();
        return static_cast<int>(EnumWrapper::LoginError::UserNotFound);
    }
    // Get the account DHT key
    std::string user_key = database->get_text_params("SELECT key FROM mappings WHERE search_term = ?1 AND content = 'user'", { primary_address });
    const auto private_key = read_account_key(neroshop::get_default_keys_path() + "/" + primary_address + ".key");
    if(private_key.empty()) {
        wallet_manager->close();
        return static_cast<int>(EnumWrapper::LoginError::MissingPrivateKey);
    }
    // Save user information in memory
    std::string display_name = database->get_text_params("SELECT search_term FROM mappings WHERE key = ?1 AND LENGTH(search_term) <= 30 AND content = 'user'", { user_key });
    std::unique_ptr<neroshop::User> seller(neroshop::Seller::on_login(*wallet_manager->getWallet()));
    user_manager->stopEscrow(); // its thread uses the wallet of the last user
    user_manager->_user = std::move(seller);
    if(user_manager->getUser() == nullptr) {
        return static_cast<int>(EnumWrapper::LoginError::UserIsNullPointer);
    }
    
    // Load RSA keys from file
    std::string keys_path = neroshop::get_default_keys_path();
    std::string public_key_path = keys_path + "/" + (primary_address + ".pub");
    const auto public_key = read_account_key(public_key_path);
    if(!public_key.empty()) user_manager->_user->set_public_key(public_key);
    user_manager->_user->set_private_key(private_key); // Set RSA private key
    user_manager->_user->renew_account(user_key);
    
    // Emit signals
    emit user_manager->userChanged();
    emit user_manager->userLogged();

    // Display message
    neroshop::log_debug("Welcome back, user " + ((!display_name.empty()) ? (display_name + " (id: " + primary_address + ")") : primary_address));
    return static_cast<int>(EnumWrapper::LoginError::Ok);
}
//----------------------------------------------------------------
int neroshop::Backend::loginWithKeys(WalletManager* wallet_manager, UserManager * user_manager) {
/*
    db::Sqlite3 * database = neroshop::get_database();
    if(!database) throw std::runtime_error("database is NULL");
    // Get the wallet from the wallet controller
    neroshop::Wallet * wallet = wallet_manager->getWallet();
    // Initialize monero wallet with existing wallet mnemonic
    std::string primary_address;
    std::string secret_view_key;
    std::string secret_spend_key;
    std::cout << "Please enter your primary address:\n";
    std::getline(std::cin, primary_address);
    std::cout << "Please enter your secret view key:\n";
    std::getline(std::cin, secret_view_key);
    std::cout << "Please enter your secret spend key (optional):\n";
    std::getline(std::cin, secret_spend_key);
    // todo: allow user to specify a custom location for the wallet keyfile or use a default location
    wallet_manager->restoreFromKeys(primary_address, secret_view_key, secret_spend_key);
    // Get the hash of the primary address
    std::string user_auth_key;// = neroshop::algo::sha256(primary_address);
    ////Validator::generate_sha256_hash(primary_address, user_auth_key); // temp
    neroshop::log_info("Primary address: \033[1;33m" + primary_address + "\033[1;37m\nSHA256 hash: " + user_auth_key);
    //$ echo -n "528qdm2pXnYYesCy5VdmBneWeaSZutEijFVAKjpVHeVd4unsCSM55CjgViQsK9WFNHK1eZgcCuZ3fRqYpzKDokqSKp4yp38" | sha256sum
    // Check database to see if user key (hash of primary address) exists
    bool user_key_found = database->get_integer_params("SELECT EXISTS(SELECT * FROM users WHERE key = $1)", { user_auth_key });
    // If user key is not found in the database, then create one. This is like registering for an account
    if(!user_key_found) {
        // In reality, this function will return false if user key is not registered in the database
        neroshop::log_error("user key not found in database. Please try again or register");
        wallet_manager->close();
        return false;
    }
    // Save user information in memory
    int user_id = database->get_integer_params("SELECT id FROM users WHERE key = $1", { user_auth_key });
    // Display message
    std::string display_name = database->get_text_params("SELECT name FROM users WHERE monero_address = $1", { primary_address });
    neroshop::log_debug("Welcome back, user " + ((!display_name.empty()) ? (display_name + " (id: " + primary_address + ")") : primary_address));
    return true;
*/
    return false;
}
//----------------------------------------------------------------
int neroshop::Backend::loginWithHW(WalletManager* wallet_manager, UserManager * user_manager) {
    return false;
}
//----------------------------------------------------------------
//----------------------------------------------------------------
QString neroshop::Backend::getPaymentCoinAsString(int paymentCoin) {
    return QString::fromStdString(get_payment_coin_as_string(static_cast<PaymentCoin>(paymentCoin)));
}
//----------------------------------------------------------------
QString neroshop::Backend::getShippingOptionAsString(int shippingOption) {
    return QString::fromStdString(get_shipping_option_as_string(static_cast<ShippingOption>(shippingOption)));
}
//----------------------------------------------------------------
//----------------------------------------------------------------
void neroshop::Backend::requestNetworkStatus() {
    if (statusPending) return;
    statusPending = true;
    auto* watcher = new QFutureWatcher<QVariantMap>(this);
    connect(watcher, &QFutureWatcher<QVariantMap>::finished, this, [this, watcher] {
        statusPending = false;
        const auto status = watcher->result();
        watcher->deleteLater();
        emit networkStatusReady(status);
    });
    watcher->setFuture(QtConcurrent::run(&Backend::getNetworkStatus));
}

// A late reply belongs to this poll alone. The worker owns its connection
// and never touches the window, even if the user closes it during a poll.
QVariantMap neroshop::Backend::getNetworkStatus() {
    Client client;
    if (!client.connect(NEROSHOP_IPC_DEFAULT_PORT, NEROSHOP_LOOPBACK_ADDRESS)) return {};
    std::vector<uint8_t> response;
    client.get("status", response, 2000);

    #if defined(NEROSHOP_USE_PROTOBUF)
    neroshop::DhtMessage resp_msg;
    if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size()))) {
        return {};
    }

    if (resp_msg.has_error()) {
        //log_trace("Received error (get): {}", resp_msg.error().DebugString());
        return {};
    } else if(resp_msg.has_response()) {
        //log_trace("Received response (get): {}", resp_msg.response().DebugString());
    }
    #endif
    
    QVariantMap network_status;
    
    #if defined(NEROSHOP_USE_PROTOBUF)
    const auto& payload = resp_msg.response().response();
    const auto& data_map = payload.data();

    auto get_int = [&](const std::string& key) -> std::optional<int> {
        auto it = data_map.find(key);
        if (it != data_map.end()) {
            try {
                return std::stoi(it->second);
            } catch (...) {
                return std::nullopt;
            }
        }
        return std::nullopt;
    };

    auto get_string = [&](const std::string& key) -> std::optional<std::string> {
        auto it = data_map.find(key);
        if (it != data_map.end()) {
            return it->second;
        }
        return std::nullopt;
    };
    
    if (auto connected_peers = get_int("connected_peers")) {
        network_status["connected_peers"] = *connected_peers;
    }
    if (auto active_peers = get_int("active_peers")) {
        network_status["active_peers"] = *active_peers;
    }
    if (auto idle_peers = get_int("idle_peers")) {
        network_status["idle_peers"] = *idle_peers;
    }
    if (auto data_count = get_int("data_count")) {
        network_status["data_count"] = *data_count;
    }
    if (auto data_ram_usage = get_int("data_ram_usage")) {
        network_status["data_ram_usage"] = *data_ram_usage;
    }
    if (auto host = get_string("host")) {
        network_status["host"] = QString::fromStdString(*host);
    }
    if (auto port = get_int("port")) {
        network_status["port"] = *port;
    }
    if (auto network_type = get_string("network_type")) {
        network_status["network_type"] = QString::fromStdString(*network_type);
    }
    #endif

    QVariantList peersList;
    #if defined(NEROSHOP_USE_PROTOBUF)
    for (const auto& node_info : payload.nodes()) {
        QVariantMap peerObject;
        peerObject.insert("id", QString::fromStdString(node_info.id()));
        peerObject.insert("address", QString::fromStdString(node_info.address()));
        peerObject.insert("port", node_info.port());
        peerObject.insert("status", node_info.status());
        if (node_info.status() == 0) {
            peerObject.insert("status_str", "Dead");
        } else if (node_info.status() == 1) {
            peerObject.insert("status_str", "Inactive");
        } else if (node_info.status() == 2) {
            peerObject.insert("status_str", "Active");
        }
        peerObject.insert("distance", node_info.distance());
        peersList.append(peerObject);
    }
    #endif
    network_status["peers"] = peersList;
    
    return network_status;
}
//----------------------------------------------------------------
void neroshop::Backend::clearHashTable() {
    if(!DaemonManager::isDaemonServerBound()) { return; }
    
    Client * client = Client::get_main_client();
    std::vector<uint8_t> response;
    client->clear(response);
    
    #if defined(NEROSHOP_USE_PROTOBUF)
    neroshop::DhtMessage resp_msg;
    if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size()))) {
        return;
    }

    if (resp_msg.has_error()) {
        //log_trace("Received error (clear): {}", resp_msg.error().DebugString());
    } else if(resp_msg.has_response()) {
        //log_trace("Received response (clear): {}", resp_msg.response().DebugString());
    }
    #endif
}
//----------------------------------------------------------------

