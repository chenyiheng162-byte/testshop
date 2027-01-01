.pragma library

function text(value, limit) {
    if (typeof value !== "string") return ""
    return value.slice(0, limit).replace(/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/g, " ").trim()
}

function seller(item, backend) {
    const id = item.seller_id
    if (typeof id !== "string" || !id || id.length > 128) return ""
    return text(backend.getDisplayNameByUserId(id) || id, 128)
}

function price(item, backend) {
    const value = item.price
    const code = item.currency
    if (typeof value !== "number" || !isFinite(value) || value < 0 || value >= 1e21 ||
            typeof code !== "string" || !/^[a-zA-Z]{2,12}$/.test(code) ||
            !backend.isSupportedCurrency(code.toUpperCase())) return NaN
    return value
}

// Tab can move focus to an item outside a Flickable's viewport.
function reveal(view, item) {
    if (!view || !item) return
    let parent = item
    while (parent && parent !== view.contentItem) parent = parent.parent
    if (!parent) return
    const y = item.mapToItem(view, 0, 0).y
    if (y < 0) view.contentY += y
    else if (y + item.height > view.height) view.contentY += y + item.height - view.height
}
