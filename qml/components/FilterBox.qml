import QtQuick 2.12
import QtQuick.Window 2.12
import "ListingData.js" as ListingData
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12
import FontAwesome 1.0
import "." as NeroshopComponents

Rectangle {
    id: filterBox
    property int selectedCategoryId: -1
    property var selectedConditions: []
    property string minPriceText: ""
    property string maxPriceText: ""
    property int minRating: 0 // 0 = any, 3 = 3+, 4 = 4+
    property bool inStockOnly: false
    property string currencyCode: "USD"
    property string currencySign: "$"
    property bool showEmptyCategories: false
    property bool collapsibleCloseVisible: false

    readonly property var focusedItem: Window.window ? Window.window.activeFocusItem : null
    onFocusedItemChanged: ListingData.reveal(filterScroll, focusedItem)
    function focusCloseButton() { closeButton.forceActiveFocus() }

    signal categoryPicked(int categoryId)
    signal clearAllRequested()
    signal closeRequested()

    readonly property int activeFilterCount: (selectedCategoryId >= 0 ? 1 : 0)
        + selectedConditions.length
        + (minPriceText.trim().length > 0 || maxPriceText.trim().length > 0 ? 1 : 0)
        + (minRating > 0 ? 1 : 0)
        + (inStockOnly ? 1 : 0)

    readonly property int maxDefaultCategories: 5
    readonly property var allCategories: Backend.getCategoryList(false) || []
    property int indexRevision: 0
    readonly property var visibleCategories: categoriesForIndex(indexRevision)
    function categoriesForIndex(revision) {
        let activeList = []
        let emptyList = []
        for (let i = 0; i < allCategories.length; ++i) {
            const cat = allCategories[i]
            if (!cat || !cat.name || cat.id == null) continue
            const cnt = Backend.getCategoryProductCount(cat.id)
            const entry = { id: cat.id, name: ListingData.text(cat.name, 80), count: cnt }
            if (cnt > 0 || cat.id === selectedCategoryId) activeList.push(entry)
            else emptyList.push(entry)
        }
        activeList.sort(function(a, b) { return b.count - a.count })
        if (showEmptyCategories || activeList.length === 0) return activeList.concat(emptyList)
        let top = activeList.slice(0, maxDefaultCategories)
        if (selectedCategoryId >= 0) {
            const hasSel = top.some(function(c) { return c.id === selectedCategoryId })
            if (!hasSel) {
                for (let j = 0; j < activeList.length; ++j) {
                    if (activeList[j].id === selectedCategoryId) {
                        top.push(activeList[j])
                        break
                    }
                }
            }
        }
        return top
    }
    readonly property int hiddenEmptyCount: Math.max(0, allCategories.length - visibleCategories.length)

    function toggleCondition(cond) {
        let next = selectedConditions.slice()
        const idx = next.indexOf(cond)
        if (idx >= 0) next.splice(idx, 1)
        else next.push(cond)
        selectedConditions = next
    }
    function hasCondition(cond) {
        return selectedConditions.indexOf(cond) >= 0
    }
    function applyPricePreset(minVal, maxVal) {
        minPriceText = minVal
        maxPriceText = maxVal
    }

    implicitWidth: 248
    implicitHeight: filterScroll.contentHeight + 24
    radius: 6
    color: NeroshopComponents.Style.surfaceColor
    border.color: NeroshopComponents.Style.borderColor
    border.width: 1
    clip: true

    Flickable {
        id: filterScroll
        anchors.fill: parent
        anchors.margins: 12
        contentWidth: width
        contentHeight: filterColumn.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: filterColumn
            width: filterScroll.width - (filterScroll.ScrollBar.vertical.visible ? 10 : 0)
            spacing: 10

            // Header
            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Text {
                    text: qsTr("Filters")
                    textFormat: Text.PlainText
                    font.bold: true
                    font.pointSize: 12
                    color: NeroshopComponents.Style.textColor
                    Accessible.role: Accessible.Heading
                }

                Rectangle {
                    visible: filterBox.activeFilterCount > 0
                    radius: 9
                    color: NeroshopComponents.Style.neroshopPurpleColor
                    implicitWidth: Math.max(18, countBadgeText.implicitWidth + 10)
                    implicitHeight: 18
                    Text {
                        id: countBadgeText
                        anchors.centerIn: parent
                        text: String(filterBox.activeFilterCount)
                        textFormat: Text.PlainText
                        font.bold: true
                        font.pointSize: 8
                        color: "#ffffff"
                    }
                }

                Item { Layout.fillWidth: true }

                NeroshopComponents.ActionButton {
                    visible: filterBox.activeFilterCount > 0
                    variant: "link"
                    fontPointSize: 9
                    text: qsTr("Reset")
                    Accessible.name: qsTr("Reset all filters")
                    onClicked: filterBox.clearAllRequested()
                }

                NeroshopComponents.ActionButton {
                    id: closeButton
                    visible: filterBox.collapsibleCloseVisible
                    variant: "ghost"
                    compact: true
                    implicitWidth: 26
                    implicitHeight: 26
                    iconText: FontAwesome.xmark
                    Accessible.name: qsTr("Close filters")
                    onClicked: filterBox.closeRequested()
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: NeroshopComponents.Style.subtleBorderColor }

            // 1. Category
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4

                Text {
                    text: qsTr("Category")
                    textFormat: Text.PlainText
                    font.bold: true
                    font.pointSize: 9.5
                    color: NeroshopComponents.Style.textColor
                }

                // "All categories" row
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 25
                    radius: 4
                    color: filterBox.selectedCategoryId < 0
                        ? (NeroshopComponents.Style.darkTheme ? NeroshopComponents.Style.neroshopPurpleShadedColor : "#e6dff5")
                        : (allCatMouse.containsMouse ? NeroshopComponents.Style.surfaceAltColor : "transparent")
                    border.color: allCatMouse.activeFocus
                        ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                        : "transparent"
                    border.width: allCatMouse.activeFocus ? 2 : 0

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        spacing: 6
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("All categories")
                            textFormat: Text.PlainText
                            font.pointSize: 9
                            font.bold: filterBox.selectedCategoryId < 0
                            color: filterBox.selectedCategoryId < 0
                                ? (NeroshopComponents.Style.darkTheme ? "#ffffff" : NeroshopComponents.Style.neroshopPurpleShadedColor)
                                : NeroshopComponents.Style.textColor
                            elide: Text.ElideRight
                        }
                    }
                    MouseArea {
                        id: allCatMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        activeFocusOnTab: true
                        cursorShape: Qt.PointingHandCursor
                        Accessible.role: Accessible.RadioButton
                        Accessible.name: qsTr("All categories")
                        Keys.onReturnPressed: if (!event.isAutoRepeat) filterBox.categoryPicked(-1)
                        Keys.onEnterPressed: if (!event.isAutoRepeat) filterBox.categoryPicked(-1)
                        Keys.onSpacePressed: if (!event.isAutoRepeat) filterBox.categoryPicked(-1)
                        onClicked: filterBox.categoryPicked(-1)
                    }
                }

                Repeater {
                    model: filterBox.visibleCategories
                    delegate: Rectangle {
                        readonly property bool selected: filterBox.selectedCategoryId === modelData.id
                        Layout.fillWidth: true
                        implicitHeight: 25
                        radius: 4
                        color: selected
                            ? (NeroshopComponents.Style.darkTheme ? NeroshopComponents.Style.neroshopPurpleShadedColor : "#e6dff5")
                            : (catRowMouse.containsMouse ? NeroshopComponents.Style.surfaceAltColor : "transparent")
                        border.color: catRowMouse.activeFocus
                            ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                            : "transparent"
                        border.width: catRowMouse.activeFocus ? 2 : 0

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 8
                            anchors.rightMargin: 8
                            spacing: 6
                            Text {
                                Layout.fillWidth: true
                                text: modelData.name
                                textFormat: Text.PlainText
                                font.pointSize: 9
                                font.bold: selected
                                color: selected
                                    ? (NeroshopComponents.Style.darkTheme ? "#ffffff" : NeroshopComponents.Style.neroshopPurpleShadedColor)
                                    : (modelData.count > 0 ? NeroshopComponents.Style.textColor : NeroshopComponents.Style.mutedTextColor)
                                elide: Text.ElideRight
                            }
                            Text {
                                text: String(modelData.count)
                                textFormat: Text.PlainText
                                font.pointSize: 8.5
                                color: selected
                                    ? (NeroshopComponents.Style.darkTheme ? "#dcd5f2" : NeroshopComponents.Style.neroshopPurpleShadedColor)
                                    : NeroshopComponents.Style.mutedTextColor
                            }
                        }
                        MouseArea {
                            id: catRowMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            activeFocusOnTab: true
                            cursorShape: Qt.PointingHandCursor
                            Accessible.role: Accessible.RadioButton
                            Accessible.name: qsTr("%1 (%2)").arg(modelData.name).arg(modelData.count)
                            Keys.onReturnPressed: if (!event.isAutoRepeat) filterBox.categoryPicked(modelData.id)
                            Keys.onEnterPressed: if (!event.isAutoRepeat) filterBox.categoryPicked(modelData.id)
                            Keys.onSpacePressed: if (!event.isAutoRepeat) filterBox.categoryPicked(modelData.id)
                            onClicked: filterBox.categoryPicked(modelData.id)
                        }
                    }
                }

                NeroshopComponents.ActionButton {
                    visible: filterBox.hiddenEmptyCount > 0 || filterBox.showEmptyCategories
                    variant: "link"
                    boldText: false
                    fontPointSize: 8.5
                    Layout.topMargin: 2
                    Layout.leftMargin: 8
                    text: filterBox.showEmptyCategories
                        ? qsTr("Show fewer categories")
                        : qsTr("Show %1 more categories").arg(filterBox.hiddenEmptyCount)
                    onClicked: filterBox.showEmptyCategories = !filterBox.showEmptyCategories
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: NeroshopComponents.Style.subtleBorderColor }

            // 2. Condition
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6

                Text {
                    text: qsTr("Condition")
                    textFormat: Text.PlainText
                    font.bold: true
                    font.pointSize: 9.5
                    color: NeroshopComponents.Style.textColor
                }

                Repeater {
                    model: [
                        { value: "New", label: qsTr("New") },
                        { value: "Used", label: qsTr("Used") },
                        { value: "Refurbished/Renewed", label: qsTr("Refurbished / Renewed") }
                    ]
                    delegate: Rectangle {
                        readonly property bool isChecked: filterBox.hasCondition(modelData.value)
                        Layout.fillWidth: true
                        implicitHeight: 26
                        radius: 4
                        color: condMouse.containsMouse ? NeroshopComponents.Style.surfaceAltColor : "transparent"
                        border.color: condMouse.activeFocus
                            ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                            : "transparent"
                        border.width: condMouse.activeFocus ? 2 : 0

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 4
                            anchors.rightMargin: 6
                            spacing: 8

                            Rectangle {
                                width: 16
                                height: 16
                                radius: 3
                                color: isChecked ? NeroshopComponents.Style.neroshopPurpleColor : "transparent"
                                border.color: isChecked ? NeroshopComponents.Style.neroshopPurpleColor : NeroshopComponents.Style.borderColor
                                border.width: 1.5
                                Text {
                                    visible: isChecked
                                    anchors.centerIn: parent
                                    text: FontAwesome.check
                                    Accessible.ignored: true
                                    font.family: FontAwesome.fontFamilySolid
                                    font.weight: Font.Black
                                    font.pixelSize: 10
                                    color: "#ffffff"
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.label
                                textFormat: Text.PlainText
                                font.pointSize: 9
                                color: NeroshopComponents.Style.textColor
                                elide: Text.ElideRight
                            }
                        }

                        MouseArea {
                            id: condMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            activeFocusOnTab: true
                            cursorShape: Qt.PointingHandCursor
                            Accessible.role: Accessible.CheckBox
                            Accessible.name: modelData.label
                            Keys.onReturnPressed: if (!event.isAutoRepeat) filterBox.toggleCondition(modelData.value)
                            Keys.onEnterPressed: if (!event.isAutoRepeat) filterBox.toggleCondition(modelData.value)
                            Keys.onSpacePressed: if (!event.isAutoRepeat) filterBox.toggleCondition(modelData.value)
                            onClicked: filterBox.toggleCondition(modelData.value)
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: NeroshopComponents.Style.subtleBorderColor }

            // 3. Price Range
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 8

                Text {
                    text: qsTr("Price (%1)").arg(filterBox.currencyCode)
                    textFormat: Text.PlainText
                    font.bold: true
                    font.pointSize: 9.5
                    color: NeroshopComponents.Style.textColor
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6

                    TextField {
                        id: minField
                        Layout.fillWidth: true
                        implicitHeight: 30
                        placeholderText: qsTr("Min")
                        placeholderTextColor: NeroshopComponents.Style.mutedTextColor
                        color: NeroshopComponents.Style.textColor
                        font.pointSize: 9
                        selectByMouse: true
                        activeFocusOnTab: true
                        inputMethodHints: Qt.ImhFormattedNumbersOnly
                        maximumLength: 18
                        validator: RegExpValidator { regExp: /[0-9]+(\.[0-9]{0,8})?/ }
                        Accessible.name: qsTr("Minimum price in %1").arg(filterBox.currencyCode)
                        text: filterBox.minPriceText
                        onTextEdited: filterBox.minPriceText = text
                        background: Rectangle {
                            radius: 4
                            color: NeroshopComponents.Style.darkTheme ? "#121218" : "#ffffff"
                            border.color: minField.activeFocus
                                ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                                : NeroshopComponents.Style.borderColor
                            border.width: minField.activeFocus ? 2 : 1
                        }
                    }

                    Text {
                        text: "–"
                        textFormat: Text.PlainText
                        color: NeroshopComponents.Style.mutedTextColor
                        font.pointSize: 9.5
                    }

                    TextField {
                        id: maxField
                        Layout.fillWidth: true
                        implicitHeight: 30
                        placeholderText: qsTr("Max")
                        placeholderTextColor: NeroshopComponents.Style.mutedTextColor
                        color: NeroshopComponents.Style.textColor
                        font.pointSize: 9
                        selectByMouse: true
                        activeFocusOnTab: true
                        inputMethodHints: Qt.ImhFormattedNumbersOnly
                        maximumLength: 18
                        validator: RegExpValidator { regExp: /[0-9]+(\.[0-9]{0,8})?/ }
                        Accessible.name: qsTr("Maximum price in %1").arg(filterBox.currencyCode)
                        text: filterBox.maxPriceText
                        onTextEdited: filterBox.maxPriceText = text
                        background: Rectangle {
                            radius: 4
                            color: NeroshopComponents.Style.darkTheme ? "#121218" : "#ffffff"
                            border.color: maxField.activeFocus
                                ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                                : NeroshopComponents.Style.borderColor
                            border.width: maxField.activeFocus ? 2 : 1
                        }
                    }
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: 5
                    Repeater {
                        model: [
                            { label: qsTr("Up to %1%2").arg(filterBox.currencySign).arg("25"), min: "", max: "25" },
                            { label: qsTr("%1%2–%1%3").arg(filterBox.currencySign).arg("25").arg("100"), min: "25", max: "100" },
                            { label: qsTr("%1%2+").arg(filterBox.currencySign).arg("100"), min: "100", max: "" }
                        ]
                        delegate: Rectangle {
                            readonly property bool active: filterBox.minPriceText === modelData.min && filterBox.maxPriceText === modelData.max
                            radius: 4
                            implicitWidth: chipLabel.implicitWidth + 12
                            implicitHeight: 24
                            color: active ? NeroshopComponents.Style.neroshopPurpleColor
                                : (chipMouse.containsMouse ? NeroshopComponents.Style.surfaceAltColor : "transparent")
                            border.color: chipMouse.activeFocus
                                ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                                : (active ? NeroshopComponents.Style.neroshopPurpleColor : NeroshopComponents.Style.borderColor)
                            border.width: chipMouse.activeFocus ? 2 : 1
                            Text {
                                id: chipLabel
                                anchors.centerIn: parent
                                text: modelData.label
                                textFormat: Text.PlainText
                                font.pointSize: 8
                                font.bold: active
                                color: active ? "#ffffff" : NeroshopComponents.Style.mutedTextColor
                            }
                            MouseArea {
                                id: chipMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                activeFocusOnTab: true
                                cursorShape: Qt.PointingHandCursor
                                Accessible.role: Accessible.Button
                                Accessible.name: modelData.label
                                Keys.onReturnPressed: if (!event.isAutoRepeat) togglePreset()
                                Keys.onEnterPressed: if (!event.isAutoRepeat) togglePreset()
                                Keys.onSpacePressed: if (!event.isAutoRepeat) togglePreset()
                                onClicked: togglePreset()
                                function togglePreset() {
                                    if (active) filterBox.applyPricePreset("", "")
                                    else filterBox.applyPricePreset(modelData.min, modelData.max)
                                }
                            }
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: NeroshopComponents.Style.subtleBorderColor }

            // 4. Minimum Rating
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4

                Text {
                    text: qsTr("Rating")
                    textFormat: Text.PlainText
                    font.bold: true
                    font.pointSize: 9.5
                    color: NeroshopComponents.Style.textColor
                }

                Repeater {
                    model: [
                        { stars: 0, label: qsTr("Any rating") },
                        { stars: 4, label: qsTr("4 & up") },
                        { stars: 3, label: qsTr("3 & up") }
                    ]
                    delegate: Rectangle {
                        readonly property bool active: filterBox.minRating === modelData.stars
                        Layout.fillWidth: true
                        implicitHeight: 26
                        radius: 4
                        color: active
                            ? (NeroshopComponents.Style.darkTheme ? NeroshopComponents.Style.neroshopPurpleShadedColor : "#e6dff5")
                            : (rateMouse.containsMouse ? NeroshopComponents.Style.surfaceAltColor : "transparent")
                        border.color: rateMouse.activeFocus
                            ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                            : "transparent"
                        border.width: rateMouse.activeFocus ? 2 : 0

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 8
                            anchors.rightMargin: 8
                            spacing: 6

                            NeroshopComponents.StarRating {
                                visible: modelData.stars > 0
                                average: modelData.stars
                                count: 1
                                starSize: 10
                                showLabel: false
                            }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.label
                                textFormat: Text.PlainText
                                font.pointSize: 9
                                font.bold: active
                                color: active
                                    ? (NeroshopComponents.Style.darkTheme ? "#ffffff" : NeroshopComponents.Style.neroshopPurpleShadedColor)
                                    : NeroshopComponents.Style.textColor
                            }
                        }
                        MouseArea {
                            id: rateMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            activeFocusOnTab: true
                            cursorShape: Qt.PointingHandCursor
                            Accessible.role: Accessible.RadioButton
                            Accessible.name: modelData.label
                            Keys.onReturnPressed: if (!event.isAutoRepeat) selectRating()
                            Keys.onEnterPressed: if (!event.isAutoRepeat) selectRating()
                            Keys.onSpacePressed: if (!event.isAutoRepeat) selectRating()
                            onClicked: selectRating()
                            function selectRating() {
                                filterBox.minRating = modelData.stars
                            }
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: NeroshopComponents.Style.subtleBorderColor }

            // 5. Availability
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 28
                radius: 4
                color: stockMouse.containsMouse ? NeroshopComponents.Style.surfaceAltColor : "transparent"
                border.color: stockMouse.activeFocus
                    ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                    : "transparent"
                border.width: stockMouse.activeFocus ? 2 : 0

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 4
                    anchors.rightMargin: 6
                    spacing: 8
                    Rectangle {
                        width: 16
                        height: 16
                        radius: 3
                        color: filterBox.inStockOnly ? NeroshopComponents.Style.neroshopPurpleColor : "transparent"
                        border.color: filterBox.inStockOnly ? NeroshopComponents.Style.neroshopPurpleColor : NeroshopComponents.Style.borderColor
                        border.width: 1.5
                        Text {
                            visible: filterBox.inStockOnly
                            anchors.centerIn: parent
                            text: FontAwesome.check
                            Accessible.ignored: true
                            font.family: FontAwesome.fontFamilySolid
                            font.weight: Font.Black
                            font.pixelSize: 10
                            color: "#ffffff"
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: qsTr("In stock only")
                        textFormat: Text.PlainText
                        font.pointSize: 9
                        font.bold: true
                        color: NeroshopComponents.Style.textColor
                    }
                }
                MouseArea {
                    id: stockMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    activeFocusOnTab: true
                    cursorShape: Qt.PointingHandCursor
                    Accessible.role: Accessible.CheckBox
                    Accessible.name: qsTr("In stock only")
                    Keys.onReturnPressed: if (!event.isAutoRepeat) toggleStock()
                    Keys.onEnterPressed: if (!event.isAutoRepeat) toggleStock()
                    Keys.onSpacePressed: if (!event.isAutoRepeat) toggleStock()
                    onClicked: toggleStock()
                    function toggleStock() {
                        filterBox.inStockOnly = !filterBox.inStockOnly
                    }
                }
            }
        }
    }
}
