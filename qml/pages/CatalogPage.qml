import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12
import FontAwesome 1.0
import "../components/ListingData.js" as ListingData
import neroshop.Enums 1.0
import neroshop.ListingsModel 1.0
import "../components" as NeroshopComponents
import "../components/PriceFormat.js" as PriceFormat

Page {
    id: catalogPage
    background: Rectangle {
        color: "transparent"
    }

    function scrollToTop() {
        if (gridView.count) gridView.currentIndex = 0
        if (listView.count) listView.currentIndex = 0
        gridView.positionViewAtBeginning()
        listView.positionViewAtBeginning()
    }

    property string searchTerm: "" // Shows all listings if neither this nor the category is set
    property int categoryId: -1
    property bool filtersExpandedWide: true
    property bool filtersDrawerOpen: false
    onNarrowWindowChanged: filtersDrawerOpen = false
    onFiltersDrawerOpenChanged: {
        if (filtersDrawerOpen) filterBox.focusCloseButton()
        else filterToggleButton.forceActiveFocus()
    }
    Keys.onEscapePressed: {
        event.accepted = filtersDrawerOpen
        filtersDrawerOpen = false
    }

    readonly property bool narrowWindow: width < 1040
    readonly property string preferredFiat: PriceFormat.preferredFiat(
        settingsDialog.currency.currentText, Settings.getString("preferred_currency"),
        Backend
    )
    readonly property string preferredSign: {
        const raw = String(Backend.getCurrencySign(preferredFiat) || "")
        return raw.trim().toUpperCase() === preferredFiat ? (preferredFiat + " ") : raw
    }
    readonly property string activeCategoryName: {
        if (categoryId < 0) return ""
        const cats = Backend.getCategoryList(false) || []
        for (let i = 0; i < cats.length; ++i) {
            if (cats[i] && cats[i].id === categoryId) return ListingData.text(cats[i].name, 80)
        }
        return ""
    }

    readonly property string pageTitleText: {
        if (searchTerm.trim().length > 0) return qsTr("Search: \"%1\"").arg(ListingData.text(searchTerm, 100))
        if (activeCategoryName.length > 0) return activeCategoryName
        return qsTr("Catalog")
    }

    readonly property var model: ListingsModel {
        searchTerm: catalogPage.searchTerm
        categoryId: catalogPage.categoryId
        hideNsfw: settingsDialog.hideNsfwProducts
        hideIllicit: settingsDialog.hideIllicitProducts
        onQueryChanged: catalogPage.resetPage()
        onSortingChanged: catalogPage.resetPage()
    }

    Timer {
        interval: 4000
        repeat: true
        running: catalogPage.visible
        onTriggered: if (catalogPage.model.refreshIndex()) ++filterBox.indexRevision
    }

    function resetPage() {
        pageModel.currentPage = 1
        Qt.callLater(scrollToTop)
    }

    CatalogFilterModel {
        id: filtered
        sourceModel: catalogPage.model
        conditions: filterBox.selectedConditions
        minimumPrice: filterBox.minPriceText ? Number(filterBox.minPriceText) : -1
        maximumPrice: filterBox.maxPriceText ? Number(filterBox.maxPriceText) : -1
        currency: catalogPage.preferredFiat
        minimumRating: filterBox.minRating
        inStockOnly: filterBox.inStockOnly
        onFiltersChanged: catalogPage.resetPage()
    }

    CatalogPageModel {
        id: pageModel
        sourceModel: filtered
        onCurrentPageChanged: Qt.callLater(catalogPage.scrollToTop)
    }

    readonly property int activeTotal: pageModel.total
    readonly property int activePageCount: pageModel.pageCount
    readonly property int activeCurrentPage: pageModel.currentPage
    readonly property bool hasAnyFilter: activeChips.length > 0
    readonly property bool hideDetails: !!settingsDialog.hideProductDetails
    readonly property int priceMode: settingsDialog.catalogPriceBox ? settingsDialog.catalogPriceBox.currentIndex : 0

    readonly property var activeChips: {
        let chips = []
        if (searchTerm.trim().length > 0)
            chips.push({ kind: "search", value: "", label: qsTr("Search: \"%1\"").arg(ListingData.text(searchTerm, 100)) })
        if (categoryId >= 0 && activeCategoryName.length > 0)
            chips.push({ kind: "category", value: "", label: qsTr("Category: %1").arg(activeCategoryName) })
        for (let i = 0; i < filterBox.selectedConditions.length; ++i) {
            const c = filterBox.selectedConditions[i]
            chips.push({ kind: "condition", value: c, label: c === "Refurbished/Renewed" ? qsTr("Refurbished") : qsTr(c) })
        }
        if (filterBox.minPriceText.trim().length > 0 || filterBox.maxPriceText.trim().length > 0) {
            const lo = filterBox.minPriceText.trim()
            const hi = filterBox.maxPriceText.trim()
            const priceLabel = (lo && hi) ? qsTr("Price: %1%2–%1%3").arg(preferredSign).arg(lo).arg(hi)
                : (lo ? qsTr("Price: %1%2+").arg(preferredSign).arg(lo)
                    : qsTr("Price: up to %1%2").arg(preferredSign).arg(hi))
            chips.push({ kind: "price", value: "", label: priceLabel })
        }
        if (filterBox.minRating > 0)
            chips.push({ kind: "rating", value: "", label: qsTr("Rating: %1★ & up").arg(filterBox.minRating) })
        if (filterBox.inStockOnly)
            chips.push({ kind: "stock", value: "", label: qsTr("In stock only") })
        return chips
    }

    function clearAllFilters() {
        searchTerm = ""
        categoryId = -1
        filterBox.selectedConditions = []
        filterBox.minPriceText = ""
        filterBox.maxPriceText = ""
        filterBox.minRating = 0
        filterBox.inStockOnly = false
    }

    function removeChip(kind, value) {
        if (kind === "search") searchTerm = ""
        else if (kind === "category") categoryId = -1
        else if (kind === "condition") filterBox.toggleCondition(value)
        else if (kind === "price") filterBox.applyPricePreset("", "")
        else if (kind === "rating") filterBox.minRating = 0
        else if (kind === "stock") filterBox.inStockOnly = false
    }

    function openProduct(item) {
        if (!item) return
        if (typeof navBar !== "undefined" && navBar) navBar.uncheckAllButtons()
        pageStack.pushPageWithProperties("qrc:/qml/pages/ProductPage.qml", { "model": item })
    }

    ColumnLayout {
        id: rootLayout
        readonly property real targetWidth: Math.min(catalogPage.width - 36, 1240)
        x: Math.round((catalogPage.width - targetWidth) / 2)
        y: 16
        width: targetWidth
        height: catalogPage.height - 32
        spacing: 12

        // Top Page Header & Controls Toolbar
        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2

                Text {
                    Layout.fillWidth: true
                    text: catalogPage.pageTitleText
                    textFormat: Text.PlainText
                    font.bold: true
                    font.pointSize: 17
                    color: NeroshopComponents.Style.textColor
                    elide: Text.ElideRight
                    Accessible.role: Accessible.Heading
                }

                Text {
                    id: pageResultsDisplay
                    Layout.fillWidth: true
                    textFormat: Text.PlainText
                    font.pointSize: 9.5
                    color: NeroshopComponents.Style.mutedTextColor
                    elide: Text.ElideRight
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                    text: {
                        if (catalogPage.activeTotal <= 0) return qsTr("0 results")
                        const start = (Math.max(1, catalogPage.activeCurrentPage) - 1) * pageModel.pageSize + 1
                        const end = Math.min(catalogPage.activeTotal, start + pageModel.pageSize - 1)
                        if (catalogPage.activePageCount > 1) {
                            return qsTr("Showing %1–%2 of %3 results · Page %4 of %5")
                                .arg(start).arg(end).arg(catalogPage.activeTotal)
                                .arg(catalogPage.activeCurrentPage).arg(catalogPage.activePageCount)
                        }
                        return catalogPage.activeTotal === 1
                            ? qsTr("1 result")
                            : qsTr("%1 results").arg(catalogPage.activeTotal)
                    }
                }
            }

            // Toolbar Controls: Filters toggle, ViewToggle, Sort dropdown
            RowLayout {
                spacing: 8

                Button {
                    id: filterToggleButton
                    objectName: "filterToggleButton"
                    readonly property bool isHighlighted: (catalogPage.narrowWindow ? catalogPage.filtersDrawerOpen : catalogPage.filtersExpandedWide) && filterBox.activeFilterCount > 0
                    implicitWidth: filterBtnRow.implicitWidth + 24
                    implicitHeight: 34
                    hoverEnabled: true
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: catalogPage.narrowWindow
                        ? (catalogPage.filtersDrawerOpen ? qsTr("Hide filters") : qsTr("Show filters"))
                        : (catalogPage.filtersExpandedWide ? qsTr("Hide filters sidebar") : qsTr("Show filters sidebar"))
                    onClicked: {
                        if (catalogPage.narrowWindow) catalogPage.filtersDrawerOpen = !catalogPage.filtersDrawerOpen
                        else catalogPage.filtersExpandedWide = !catalogPage.filtersExpandedWide
                    }
                    Keys.onReturnPressed: if (!event.isAutoRepeat) clicked()
                    Keys.onEnterPressed: if (!event.isAutoRepeat) clicked()
                    Keys.onSpacePressed: if (!event.isAutoRepeat) clicked()

                    background: Rectangle {
                        radius: 5
                        color: filterToggleButton.isHighlighted
                            ? (filterToggleButton.hovered ? NeroshopComponents.Style.primaryButtonHoverColor : NeroshopComponents.Style.primaryButtonColor)
                            : (filterToggleButton.hovered ? NeroshopComponents.Style.surfaceAltColor : NeroshopComponents.Style.surfaceColor)
                        border.color: filterToggleButton.activeFocus
                            ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                            : (filterToggleButton.isHighlighted ? "transparent" : NeroshopComponents.Style.borderColor)
                        border.width: filterToggleButton.activeFocus ? 2 : 1
                    }
                    contentItem: Item {
                        Row {
                            id: filterBtnRow
                            anchors.centerIn: parent
                            spacing: 7
                            // Crisp 3-bar funnel/filter vector icon
                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 2.5
                                readonly property color barColor: filterToggleButton.isHighlighted ? "#ffffff" : NeroshopComponents.Style.textColor
                                Rectangle { width: 13; height: 1.8; radius: 0.9; anchors.horizontalCenter: parent.horizontalCenter; color: parent.barColor }
                                Rectangle { width: 9;  height: 1.8; radius: 0.9; anchors.horizontalCenter: parent.horizontalCenter; color: parent.barColor }
                                Rectangle { width: 5;  height: 1.8; radius: 0.9; anchors.horizontalCenter: parent.horizontalCenter; color: parent.barColor }
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: filterBox.activeFilterCount > 0
                                    ? qsTr("Filters (%1)").arg(filterBox.activeFilterCount)
                                    : qsTr("Filters")
                                textFormat: Text.PlainText
                                font.pointSize: 9.5
                                font.bold: filterToggleButton.isHighlighted
                                color: filterToggleButton.isHighlighted ? "#ffffff" : NeroshopComponents.Style.textColor
                            }
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        onPressed: mouse.accepted = false
                        cursorShape: Qt.PointingHandCursor
                    }
                }

                NeroshopComponents.ViewToggle {
                    id: viewToggle
                    objectName: "viewToggle"
                }

                ComboBox {
                    id: sortBox
                    objectName: "sortBox"
                    implicitWidth: catalogPage.narrowWindow ? 168 : 196
                    implicitHeight: 34
                    activeFocusOnTab: true
                    hoverEnabled: true
                    Accessible.name: qsTr("Sort by: %1").arg(currentText)
                    model: [
                        qsTr("Default"),
                        qsTr("Oldest"),
                        qsTr("Most Recent"),
                        qsTr("Name - A to Z"),
                        qsTr("Price - Low to High"),
                        qsTr("Price - High to Low")
                    ]
                    readonly property var sortModes: [
                        Enum.Sorting.SortNone,
                        Enum.Sorting.SortByOldest,
                        Enum.Sorting.SortByMostRecent,
                        Enum.Sorting.SortByAlphabeticalOrder,
                        Enum.Sorting.SortByPriceLowest,
                        Enum.Sorting.SortByPriceHighest
                    ]
                    Component.onCompleted: {
                        const saved = sortModes.indexOf(settingsDialog.lastUsedListingSorting)
                        currentIndex = saved < 0 ? 0 : saved
                        if (saved >= 0) catalogPage.model.sorting = sortModes[saved]
                    }
                    onActivated: {
                        catalogPage.model.sorting = sortModes[currentIndex]
                        settingsDialog.lastUsedListingSorting = sortModes[currentIndex]
                    }

                    background: Rectangle {
                        radius: 5
                        color: sortBox.hovered ? NeroshopComponents.Style.surfaceAltColor : NeroshopComponents.Style.surfaceColor
                        border.color: sortBox.activeFocus
                            ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                            : NeroshopComponents.Style.borderColor
                        border.width: sortBox.activeFocus ? 2 : 1
                    }
                    contentItem: RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 28
                        spacing: 6
                        Text {
                            text: FontAwesome.sort
                            Accessible.ignored: true
                            font.family: FontAwesome.fontFamilySolid
                            font.weight: Font.Black
                            font.pixelSize: 11
                            color: NeroshopComponents.Style.mutedTextColor
                        }
                        Text {
                            Layout.fillWidth: true
                            text: sortBox.displayText
                            textFormat: Text.PlainText
                            font.pointSize: 9.5
                            color: NeroshopComponents.Style.textColor
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                    }
                    indicator: Text {
                        anchors.right: parent.right
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: FontAwesome.chevronDown
                        Accessible.ignored: true
                        font.family: FontAwesome.fontFamilySolid
                        font.weight: Font.Black
                        font.pixelSize: 10
                        color: NeroshopComponents.Style.mutedTextColor
                    }
                    delegate: ItemDelegate {
                        width: sortBox.width
                        highlighted: sortBox.highlightedIndex === index
                        background: Rectangle {
                            color: parent.highlighted ? NeroshopComponents.Style.surfaceAltColor : NeroshopComponents.Style.surfaceColor
                        }
                        contentItem: Text {
                            text: modelData
                            textFormat: Text.PlainText
                            font.pointSize: 9.5
                            font.bold: sortBox.currentIndex === index
                            color: sortBox.currentIndex === index ? NeroshopComponents.Style.linkColor : NeroshopComponents.Style.textColor
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                    }
                    popup: Popup {
                        y: sortBox.height + 2
                        width: sortBox.width
                        implicitHeight: contentItem.implicitHeight + 2
                        padding: 1
                        background: Rectangle {
                            radius: 5
                            color: NeroshopComponents.Style.surfaceColor
                            border.color: NeroshopComponents.Style.borderColor
                        }
                        contentItem: ListView {
                            clip: true
                            implicitHeight: contentHeight
                            model: sortBox.popup.visible ? sortBox.delegateModel : null
                            currentIndex: sortBox.highlightedIndex
                            ScrollIndicator.vertical: ScrollIndicator {}
                        }
                    }
                }
            }
        }

        // Active Filter Chips Bar
        Flow {
            visible: catalogPage.activeChips.length > 0
            Layout.fillWidth: true
            spacing: 6

            Repeater {
                model: catalogPage.activeChips
                delegate: Rectangle {
                    radius: 4
                    color: NeroshopComponents.Style.surfaceAltColor
                    border.color: chipArea.activeFocus
                        ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                        : NeroshopComponents.Style.borderColor
                    border.width: chipArea.activeFocus ? 2 : 1
                    implicitWidth: chipRow.implicitWidth + 14
                    implicitHeight: 26

                    Row {
                        id: chipRow
                        anchors.centerIn: parent
                        spacing: 6
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            width: implicitWidth > 200 ? 200 : undefined
                            elide: Text.ElideRight
                            text: modelData.label
                            textFormat: Text.PlainText
                            font.pointSize: 8.5
                            color: NeroshopComponents.Style.textColor
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: FontAwesome.xmark
                            Accessible.ignored: true
                            font.family: FontAwesome.fontFamilySolid
                            font.weight: Font.Black
                            font.pixelSize: 10
                            color: NeroshopComponents.Style.mutedTextColor
                        }
                    }

                    MouseArea {
                        id: chipArea
                        anchors.fill: parent
                        hoverEnabled: true
                        activeFocusOnTab: true
                        cursorShape: Qt.PointingHandCursor
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("Remove filter %1").arg(modelData.label)
                        Accessible.onPressAction: catalogPage.removeChip(modelData.kind, modelData.value)
                        Keys.onReturnPressed: if (!event.isAutoRepeat) catalogPage.removeChip(modelData.kind, modelData.value)
                        Keys.onEnterPressed: if (!event.isAutoRepeat) catalogPage.removeChip(modelData.kind, modelData.value)
                        Keys.onSpacePressed: if (!event.isAutoRepeat) catalogPage.removeChip(modelData.kind, modelData.value)
                        onClicked: catalogPage.removeChip(modelData.kind, modelData.value)
                    }
                }
            }

            NeroshopComponents.ActionButton {
                variant: "link"
                fontPointSize: 8.5
                implicitWidth: 64
                implicitHeight: 26
                text: qsTr("Clear all")
                onClicked: catalogPage.clearAllFilters()
            }
        }

        // Main Split Content Area: Left Filter Sidebar + Right Catalog Results
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Rectangle {
                visible: catalogPage.filtersDrawerOpen
                anchors.fill: parent
                color: NeroshopComponents.Style.darkTheme ? "#990c0c10" : "#66141419"
                z: 1
                MouseArea {
                    anchors.fill: parent
                    onClicked: catalogPage.filtersDrawerOpen = false
                }
            }

            NeroshopComponents.FilterBox {
                id: filterBox
                objectName: "filterBox"
                visible: catalogPage.narrowWindow ? catalogPage.filtersDrawerOpen : catalogPage.filtersExpandedWide
                width: catalogPage.narrowWindow ? 280 : 248
                height: parent.height
                z: 2
                selectedCategoryId: catalogPage.categoryId
                currencyCode: catalogPage.preferredFiat
                currencySign: catalogPage.preferredSign
                collapsibleCloseVisible: catalogPage.narrowWindow
                onCategoryPicked: function(catId) { catalogPage.categoryId = catId }
                onClearAllRequested: catalogPage.clearAllFilters()
                onCloseRequested: catalogPage.filtersDrawerOpen = false
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.leftMargin: filterBox.visible && !catalogPage.narrowWindow ? filterBox.width + 16 : 0
                enabled: !catalogPage.filtersDrawerOpen
                spacing: 12

                // Empty State Card
                Item {
                    visible: catalogPage.activeTotal === 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    NeroshopComponents.SectionCard {
                        anchors.centerIn: parent
                        width: Math.min(parent.width, 460)
                        cardPadding: 18
                        contentSpacing: 12

                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            width: 46
                            height: 46
                            radius: 28
                            color: NeroshopComponents.Style.surfaceAltColor
                            border.color: NeroshopComponents.Style.subtleBorderColor
                            Text {
                                anchors.centerIn: parent
                                text: FontAwesome.store
                                Accessible.ignored: true
                                font.family: FontAwesome.fontFamilySolid
                                font.weight: Font.Black
                                font.pixelSize: 24
                                color: NeroshopComponents.Style.neroshopPurpleTintedColor
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            textFormat: Text.PlainText
                            font.bold: true
                            font.pointSize: 14
                            color: NeroshopComponents.Style.textColor
                            text: catalogPage.hasAnyFilter
                                ? qsTr("No matching listings")
                                : qsTr("No listings found")
                        }

                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.WordWrap
                            textFormat: Text.PlainText
                            font.pointSize: 10
                            color: NeroshopComponents.Style.mutedTextColor
                            text: catalogPage.searchTerm.trim().length > 0
                                ? qsTr("No items matched \"%1\" with your current filters. Try a broader search or reset your filters.").arg(ListingData.text(catalogPage.searchTerm, 100))
                                : (catalogPage.hasAnyFilter
                                    ? qsTr("No listings match the selected filters. Try widening the price range or clearing active filters.")
                                    : qsTr("There are no listings available right now. Check back shortly as network peers sync new items."))
                        }

                        RowLayout {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.topMargin: 4
                            spacing: 10

                            NeroshopComponents.ActionButton {
                                visible: catalogPage.hasAnyFilter
                                variant: "primary"
                                compact: true
                                text: qsTr("Clear filters")
                                onClicked: catalogPage.clearAllFilters()
                            }

                            NeroshopComponents.ActionButton {
                                variant: catalogPage.hasAnyFilter ? "secondary" : "primary"
                                compact: true
                                text: qsTr("Browse Home")
                                onClicked: {
                                    if (typeof navBar !== "undefined" && navBar) navBar.uncheckAllButtons()
                                    pageStack.pushPage("qrc:/qml/pages/HomePage.qml", StackView.Immediate)
                                }
                            }
                        }
                    }
                }

                // Grid / List Stack
                StackLayout {
                    id: catalogStack
                    visible: catalogPage.activeTotal > 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: viewToggle.currentIndex
                    clip: true

                    NeroshopComponents.CatalogGrid {
                        id: gridView
                        objectName: "catalogGrid"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        model: catalogStack.currentIndex === 0 ? pageModel : null
                        hideDetails: catalogPage.hideDetails
                        priceMode: catalogPage.priceMode
                        preferredFiat: catalogPage.preferredFiat
                        onOpenProductRequested: function(item) { catalogPage.openProduct(item) }
                    }

                    NeroshopComponents.CatalogList {
                        id: listView
                        objectName: "catalogList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        model: catalogStack.currentIndex === 1 ? pageModel : null
                        hideDetails: catalogPage.hideDetails
                        priceMode: catalogPage.priceMode
                        preferredFiat: catalogPage.preferredFiat
                        onOpenProductRequested: function(item) { catalogPage.openProduct(item) }
                    }
                }

                // Pagination Bar
                NeroshopComponents.PaginationBar {
                    id: pagination
                    objectName: "paginationBar"
                    visible: catalogPage.activeTotal > 0
                    Layout.alignment: Qt.AlignHCenter
                    currentIndex: Math.max(0, catalogPage.activeCurrentPage - 1)
                    count: catalogPage.activePageCount
                    onPageRequested: function(page) { pageModel.currentPage = page }
                }
            }
        }
    }
}
