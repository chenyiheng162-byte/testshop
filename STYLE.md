# neroshop QML Style Guide

A draft for anyone writing or restyling neroshop pages (`QtQuick 2.12`, `QtQuick.Controls 2.12`). Every value comes from `qml/components/Style.qml` and the updated shopping pages. Always set `textFormat: Text.PlainText` on user or network strings.

## Where each component lives (verified against `layters/testshop` `main`)

Several components below are not on `main` yet. Until #395 and #399 are merged, match the values in Section 1 and Section 2.

| Component / file | On `main`? | Where it lands / updates |
|---|---|---|
| `Style.qml` | Yes (2-theme subset) | `#395` adds `PurpleDust` split plus `linkHoverColor`, `errorColor`, `primaryButton*`, `star*` |
| `ActionButton.qml`, `SectionCard.qml`, `NoticeBanner.qml` | No | `#395` (also included in `#399`) |
| `PriceDisplay.qml`, `StarRating.qml`, `QuantityStepper.qml` | No | `#395` |
| `CartItemRow.qml`, `CartSummary.qml`, `ProductGallery.qml` | No | `#395` |
| `CheckoutSummary.qml`, `OrderCheckoutPage.qml` (recessed inputs) | Partial (`OrderCheckoutPage` only) | `#399` |
| `ListingCard.qml` | No | Upcoming Home and Catalog PR |
| `FilterBox.qml`, `ViewToggle.qml`, `PaginationBar.qml`, `CatalogPage` (`sortBox`) | Yes (old style) | Restyled in upcoming Home and Catalog PR |
| `OrderCard.qml`, `OrdersPage.qml` (inline dialog) | Yes | On `main`; extract the inline dialog into a shared component before reuse |

## 1. Colors (`qml/components/Style.qml`)

Bind to `Style.*` tokens instead of hardcoding hex colors.

| Role | Property | `DefaultDark` | `PurpleDust` | `DefaultLight` |
|---|---|---|---|---|
| Window canvas | `Style.getColorsFromTheme()[0]` | `#131415` | `#141419` | `#c1c1c5` |
| Header / footer bar | `Style.getColorsFromTheme()[1]` | `#202020` | `#292933` | `#909093` |
| Card / panel surface | `Style.surfaceColor` | `#1b1c1e` | `#1c1c24` | `#e8e8ec` |
| Nested panel / header / hover | `Style.surfaceAltColor` | `#242629` | `#252530` | `#d7d7da` |
| Primary border | `Style.borderColor` | `#36383d` | `#383847` | `#a8a8b0` |
| Divider / nested border | `Style.subtleBorderColor` | `#2d2f33` | `#2d2d3a` | `#b8b8c0` |
| Primary text | `Style.textColor` | `#f2f2f2` | `#f2f2f7` | `#141419` |
| Muted text | `Style.mutedTextColor` | `#b3b6bc` | `#b4b4c6` | `#3f3f4a` |
| Link / accent text | `Style.linkColor` | `#a899d4` | `#a899d4` | `#453775` |
| Link hover / focus ring | `Style.linkHoverColor` | `#c4b8e8` | `#c4b8e8` | `#2f2259` |
| Primary button hover | `Style.primaryButtonHoverColor` | `#7867a3` | `#7867a3` | `#5c4d84` |
| Success | `Style.successColor` | `#6dd17c` | `#6dd17c` | `#165221` |
| Warning (icon / border) | `Style.warningColor` | `#f2b84b` | `#f2b84b` | `#663d00` |
| Warning banner bg / text | `warningBgColor` / `warningTextColor` | `#332a18` / `#f5cb6e` | `#332a18` / `#f5cb6e` | `#f4e8cc` / `#633c00` |
| Error (icon / border) | `Style.errorColor` | `#f27474` | `#f27474` | `#8c1616` |
| Error banner bg / text | `errorBgColor` / `errorTextColor` | `#381d22` / `#f7a1a1` | `#381d22` / `#f7a1a1` | `#f5dada` / `#7d1515` |
| Star lit / empty | `starColor` / `starEmptyColor` | `#f2b84b` / `#5a5a6e` | `#f2b84b` / `#5a5a6e` | `#8f5b00` / `#8a8a96` |

Shared across all themes: `primaryButtonColor` / `neroshopPurpleColor` (`#6b5b95`), `neroshopPurpleTintedColor` (`#8071a8`), `neroshopPurpleShadedColor` (`#39304f`), `primaryButtonTextColor` (`#ffffff`), and `moneroOrangeColor` (`#ff6600`, Monero icon only).

Contrast check (computed across all three themes):
- Body and status text on canvas, `surfaceColor`, `surfaceAltColor`, `warningBgColor`, `errorBgColor`, and primary buttons all pass WCAG 4.5:1 (lowest is white on `primaryButtonHoverColor` in dark themes at 4.92:1).
- Fails on `DefaultLight` chrome (`#909093`): only `textColor` (5.77:1) reaches 4.5:1. `mutedTextColor` (3.26:1), `linkColor` (3.21:1), `linkHoverColor` (4.42:1), `successColor` (2.91:1), `warningColor` (2.95:1), `errorColor` (2.94:1), and `primaryButtonColor` (1.86:1) do not. Put light-theme chrome controls inside `surfaceColor` pills or use `textColor`.
- Focus rings (3:1 target): `Style.linkHoverColor` passes everywhere (7.83:1 to 14.06:1). The current `ActionButton` focus border using `neroshopPurpleColor` fails 3:1 on dark surfaces (2.89:1 dark, 2.87:1 PurpleDust).
- Resting input borders (3:1 target): `Style.borderColor` is currently below 3:1 in all three themes (1.45:1 to 1.60:1 dark, 1.93:1 light surface, 2.36:1 light white input). Invalid borders (`errorColor`) pass (6.06:1 to 9.37:1). `starEmptyColor` is 2.52:1 to 2.79:1 on `surfaceColor`. Follow-up: add a dedicated `inputBorderColor` token at 3:1+ for form fields.

## 2. Type, spacing, radii, and borders

- Fonts: Qt default sans for UI copy, `FontAwesome.fontFamilySolid` (`Font.Black`) for icons, `FontAwesome.fontFamilyBrands` for Monero, `"monospace"` (or `Style.fontFiraCodeRegular.name`) only for addresses, hashes, keys, and seeds.
- Sizes (`font.pointSize`): 17pt bold page title, 13pt bold card or dialog title (14pt empty-state title), 10pt body/inputs (11pt bold primary CTA), 9 to 9.5pt labels/metadata/compact buttons, 8 to 8.5pt bold badges, 15pt bold emphasized XMR total (`PriceDisplay`).
- Spacing: 18px page margin (12px below 1024px), 16px card padding and column gap (12px compact, 24px empty state), 10 to 12px section gap, 6 to 8px inline gap.
- Radii: 6px cards and dialogs, 5px normal buttons, sub-panels, banners, dropdowns, thumbnails, 4px compact buttons, inputs, badges, chips, `height / 2` icon buttons and count pills.
- Borders: 1px `borderColor` (outer cards, inputs, buttons), 1px `subtleBorderColor` (dividers, nested rows), 2px `linkHoverColor` (keyboard focus).

## 3. Components to use

- Buttons (`qml/components/ActionButton.qml`): use `variant: "primary"` (`#6b5b95`, white 11pt bold, height 40), `"secondary"` (`surfaceColor`, `borderColor`, 10pt), or `"danger"` (transparent, `borderColor`, error tint on hover). Add `compact: true` for desktop toolbars and cards (height 28, radius 4, 9pt). Also supports `"icon"` (34x34 pill), `"link"`, and `"ghost"`.
  - Exception: "Add item" on the Store page keeps its original green: `#506d13`, hover `#58751c`, pressed `#445f12`, white text.
- Input fields (`OrderCheckoutPage.qml` field pattern): Qt `TextField` / `TextArea`, height 34 to 36 (30 to 32 compact), radius 4, recessed fill `Style.darkTheme ? Style.getColorsFromTheme()[0] : "#ffffff"`, 1px `borderColor`, 2px `linkHoverColor` on focus, 1px `errorColor` when invalid, `placeholderTextColor: Style.mutedTextColor`, `selectByMouse: true`.
- Dropdowns (`CatalogPage` `sortBox` pattern; update `qml/components/ComboBox.qml` to match): height 34, radius 5, `surfaceColor` fill (`surfaceAltColor` hover), 1px `borderColor`, popup `surfaceColor` with `borderColor` and radius 5, selected item in `linkColor` bold.
- Cards: `SectionCard.qml` for panels (radius 6, `surfaceColor`, `borderColor`, padding 16), `ListingCard.qml` for products, `OrderCard.qml` for orders. Nested panels inside a card use radius 5, `surfaceAltColor`, 1px `subtleBorderColor`.
- Table and list rows: `CartItemRow.qml`, `CheckoutSummary.qml`, or `CatalogList.qml`. Group header bar uses `surfaceAltColor` + `borderColor`; rows use `surfaceColor` + `subtleBorderColor`, 8x12 padding, `ListingThumbnail` (52 to 60px, radius 5), `QuantityStepper.qml`, `PriceDisplay.qml`, and compact `ActionButton`. Never lay out columns with hardcoded `x:` positions.
- Status badges (`OrderCard.qml` and `ListingCard.qml` pattern): `Rectangle` radius 4, 1px border, 8 to 8.5pt bold, padding 3px 7px. Error uses `errorBgColor`/`errorColor`/`errorTextColor`; warning uses `warningBgColor`/`warningColor`/`warningTextColor`; success uses transparent/`successColor`; neutral uses `surfaceAltColor`/`subtleBorderColor`/`mutedTextColor`; numeric count pills use `neroshopPurpleColor` with white 8pt bold and radius 9.
- Inline alerts and empty states: use `NoticeBanner.qml` (`tone: "warning"` or `"error"`, optional `actionText`). Empty states use a centered `SectionCard` (max width 440 to 460, padding 24, purple icon, 14pt bold heading, wrapped 10pt `mutedTextColor` copy, primary `ActionButton`).
- Dialogs: match the in-window `Dialog` in `OrdersPage.qml` (modal, centered, `Math.min(480, parent.width - 40)`, padding 20, radius 6, `surfaceColor`, `borderColor`, 13pt bold title, right-aligned `ActionButton` footer). Because that dialog is currently inline inside `OrdersPage.qml`, extract it into a shared component (such as `qml/components/AppDialog.qml`) before reusing it on other pages.
- Pagination: `PaginationBar.qml` (height 34, buttonWidth 94, `Page [46x32] of N`, spacing 8).

## 4. Responsive breakpoints and touch rules

- Wide (`>= 1024px`): two-column layouts (`CatalogPage` 248px sidebar + grid, `ProductPage` split, `CartPage` list + 320px summary, `OrderCheckoutPage` two columns), 18px outer margin.
- Medium (`640px to 1023px`): stack two-column views into one column, switch sidebars (`FilterBox`, `MessagesPage` list) to drawers or toggles, 12px outer margin, 2 to 3 grid columns.
- Large phone (`420px to 639px`): single-column pages, 2-column compact product grids (1-column for list/order/cart rows), wrap toolbars and metadata with `Flow`, dialog footer buttons share the full width in equal halves.
- Narrow phone (`< 420px`): single-column everywhere (including `HomePage` and `CatalogGrid` dropping to 1 column), full-width primary buttons, stack price and action controls under titles, never use fixed widths above 300px without `Math.min(parent.width, ...)`. Always set `Layout.minimumWidth: 0` on wrapping items inside `RowLayout`.
- Touch targets (below 640px or touch devices): every tappable control needs a minimum `44 x 44 px` hit area with at least `8px` gap between neighbors. Any `compact: true` 28px button must scale up below 640px to `40px` visual height (with transparent hit padding to 44px, `leftPadding/rightPadding: 12`, 10pt text). Icon buttons scale from 34px to `44 x 44 px`.

## 5. Current inconsistencies and decisions

| Area | Inconsistency in repo | Standard to follow |
|---|---|---|
| Buttons | `ActionButton` vs `EscrowButton` (`pixelSize`, hardcoded colors) vs raw green/red buttons in `StorePage`/`MainPage` | Use `ActionButton` everywhere; add `checkable` to `ActionButton` and retire `EscrowButton` |
| PaginationBar | `Previous` uses compact `ActionButton` (9pt, r:4) while `Next` uses raw `Button` (10pt, r:5) | Switch both to `ActionButton` with identical height 34, radius 5, 10pt |
| Focus ring | Mix of `neroshopPurpleColor`, `#b5a5ff`, and `linkHoverColor` | Use 2px `Style.linkHoverColor` everywhere |
| Input fill | Recessed (`getColorsFromTheme()[0]` / `#ffffff`) vs `surfaceAltColor` vs `#101010`/`"lightblue"` | Use recessed fill, radius 4, height 34 to 36 |
| Dropdowns | `ComboBox.qml` hardcodes `#d3d3d3` light grey; `CatalogPage` hand-rolls `sortBox` | Update `ComboBox.qml` to match `CatalogPage.sortBox` |
| Dialogs | Four styles (`OrdersPage`, `MessageBox`/`OpenAliasDialog`, `ProfilePage`, `SettingsDialog`) | Extract `OrdersPage` dialog into a shared component and align `MessageBox` to it |
| Toasts | `Toast.qml` hardcodes pastel colors (`#FFC9C6`, `#FFFFE0`, etc.) and radius 8 | Align `Toast.qml` to `Style` semantic colors and radius 5 |
| Card radii | 6px (`SectionCard`) vs 7px (`ProfilePage`/`MessagesPage`) vs 15px (`WalletPage`) | Always 6px outer, 5px nested, 4px inputs and badges |
| Breakpoints | Mixed 1040, 1024, 960, 800, 760, 560, or none (`ProductPage`, `CartPage`) | Consolidate on 1024, 640, and 420 |
