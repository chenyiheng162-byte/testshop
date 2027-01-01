#include "core/market/image_record.hpp"
#include "core/market/product.hpp"
#include "core/protocol/p2p/signed_text.hpp"
#include "core/tools/base64.hpp"
#include <openssl/evp.h>
#include <cassert>
#include <iostream>

using nlohmann::json;

namespace neroshop {
// Exercise Serializer::sign without starting a Monero wallet. Only the signing
// primitive is replaced. Both readers must verify exactly the bytes we signed.
enum class monero_message_signature_type { SIGN_WITH_SPEND_KEY };
struct Wallet {
    EVP_PKEY* key = nullptr;
    bool canSign = true;
    Wallet() {
        auto* ctx = EVP_PKEY_CTX_new_id(EVP_PKEY_ED25519, nullptr);
        assert(ctx && EVP_PKEY_keygen_init(ctx) == 1);
        assert(EVP_PKEY_keygen(ctx, &key) == 1);
        EVP_PKEY_CTX_free(ctx);
    }
    ~Wallet() { EVP_PKEY_free(key); }

    std::string sign_message(const std::string& text, monero_message_signature_type) const {
        if (!canSign) return {};
        auto ctx = EVP_MD_CTX_new();
        unsigned char signature[64];
        size_t size = sizeof(signature);
        assert(EVP_DigestSignInit(ctx, nullptr, nullptr, nullptr, key) == 1);
        assert(EVP_DigestSign(ctx, signature, &size, reinterpret_cast<const unsigned char*>(text.data()), text.size()) == 1);
        EVP_MD_CTX_free(ctx);
        return base64_encode(std::string(reinterpret_cast<char*>(signature), size));
    }
    bool verify(const json& listing, const std::string& text) const {
        const auto sig = base64_decode(listing.at("signature").get<std::string>());
        auto ctx = EVP_MD_CTX_new();
        assert(EVP_DigestVerifyInit(ctx, nullptr, nullptr, nullptr, key) == 1);
        const int ok = EVP_DigestVerify(ctx, reinterpret_cast<const unsigned char*>(sig.data()), sig.size(),
                                       reinterpret_cast<const unsigned char*>(text.data()), text.size());
        EVP_MD_CTX_free(ctx);
        return ok == 1;
    }
};
struct Serializer {
    static std::pair<std::string, std::string> sign(const std::string&, const Wallet&);
};
// The real serializer logs a failed signing attempt and returns no record.
inline void log_error(const char*) {}
#include "sign.inc"
}

int main() {
    using namespace neroshop;
    Wallet wallet;
    const std::string hash(64, 'a');
    const Image original{hash + ".png", 700, 0, "", {hash}, 524288};
    const json oldImage = {{"name", hash + ".png"}, {"size", 700}, {"id", 0},
                           {"piece_size", 524288}, {"pieces", {hash}}};
    const json old = {{"metadata", "listing"}, {"id", "item"}, {"seller_id", "seller"},
                      {"product", {{"images", json::array({oldImage})}}}};
    const std::string digest(64, 'b');
    const Image thumb{digest + ".jpg", 512, 0, "", {digest}, 32768};
    json empty = json::object();
    images::write_product_images(empty, {}, thumb);
    assert(empty.empty());
    for (bool modern : {false, true}) {
        auto data = old;
        data.erase("product");
        Product selected;
        selected.add_image(original);
        if (modern) selected.set_thumbnail(thumb);
        Product copied(selected);
        Product published(std::move(copied));
        assert(!copied.get_thumbnail());
        images::write_product_images(data["product"], published.get_images(), published.get_thumbnail());
        if (!modern) assert(data == old);
        wallet.canSign = false;
        assert(Serializer::sign(data.dump(), wallet).second.empty());
        wallet.canSign = true;
        const auto [key, wire] = Serializer::sign(data.dump(), wallet);
        assert(key == crypto::sha3_256(wire));
        auto listing = json::parse(wire);
        // #412 reads only the gallery and signs every key except the signature.
        auto legacy = listing;
        legacy.erase("signature");
        assert(wallet.verify(listing, legacy.dump()));
        assert(legacy.at("product").at("images") == old.at("product").at("images"));
        const auto& product = listing.at("product");
        assert(wallet.verify(listing, get_signed_text(wire)));
        const auto cover = images::read_manifest(product.at("images").front());
        assert(cover && cover->pieces == original.pieces);
        assert(product.contains("thumbnail_image") == modern);
        auto stock = listing;
        stock["quantity"] = 4;
        const auto edited = Serializer::sign(stock.dump(), wallet).second;
        assert(json::parse(edited).at("product") == product);
        assert(wallet.verify(json::parse(edited), get_signed_text(edited)));
        if (modern) {
            const auto parsed = images::read_manifest(product.at("thumbnail_image"), true);
            assert(parsed && parsed->pieces == thumb.pieces && product.at("thumbnail_image") == images::record(thumb));
            listing["product"]["thumbnail_image"]["size"] = 513;
            assert(!wallet.verify(listing, get_signed_text(listing.dump())));
            listing["product"].erase("thumbnail_image");
        } else {
            listing["product"]["thumbnail_image"] = images::record(thumb);
        }
        assert(!wallet.verify(listing, get_signed_text(listing.dump())));
        const auto updated = Serializer::sign(listing.dump(), wallet);
        assert(wallet.verify(json::parse(updated.second), get_signed_text(updated.second)));
    }
    std::cout << "Signed listing compatibility passed\n";
}
