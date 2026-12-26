import QtQuick 2.12

Item {
    id: root

    default property alias content: container.data
    // The software renderer draws no ShaderEffect: show the banner without rounded corners there.
    readonly property bool software: GraphicsInfo.api === GraphicsInfo.Software

    Item {
        id: container
        visible: root.software
        layer.enabled: !root.software
        anchors.fill: root.visible ? parent : undefined
    }

    Rectangle {
        id: mask
        anchors.fill: container
        radius: 15
        layer.enabled: true
        visible: false
    }

    ShaderEffect {
        visible: !root.software
        property var source: container
        property var maskSource: mask

        width: container.width
        height: container.height
        // For Qt5
        fragmentShader: "qrc:/assets/shaders/opacity_mask_qt5.fsh"
        // For Qt6
        // fragmentShader: "qrc:/assets/shaders/opacity_mask_qt6.frag.qsb"
    }
}
