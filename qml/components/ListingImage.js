function source(listing) {
    if (!listing || !listing.key) return ""
    const first = listing.product_images && listing.product_images[0]
    const name = (first && first.name) || "thumbnail.jpg"
    return "image://listing?id=" + listing.key + "&image_id=" + name
}
