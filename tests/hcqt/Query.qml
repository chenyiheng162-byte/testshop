import QtQuick 2.12
import QtQuick.Controls 2.12
import "qrc:/qml/components" as NC
Rectangle {
    width: 520; height: 180; color: "#34343a"
    property int searches: 0
    property string result
    property string query: bar.children[0].text
    property alias committed: bar.searchTerm
    property var settingsDialog: ({hideNsfwProducts: true, hideIllicitProducts: true})
    QtObject { id: navBar; function uncheckAllButtons() {} }
    QtObject {
        id: pageStack
        function pushPageWithProperties(url, params, mode) {
            result = params.searchTerm
            searches++
        }
    }
    NC.SearchBar { id: bar; x: 20; y: 20 }
}
