"""Give anonymous or ambiguous visual items stable names in BOTH disposable builds."""
from pathlib import Path

# All anchors occur inside the actual item, never on a Popup, Window or Repeater.
TAGS = {
    "components/ComboBox": {
        "text: control.textRole": "ciChoice"
    },
    "components/ProductDialog": {
        "id: currencyBox": "ciCurrency",
        "anchors.centerIn: parent // This is not necessary since the image": "ciPreview"
    },
    "components/SettingsDialog": {
        "id: themeBox": "ciTheme"
    },
    "components/InventoryTable": {
        "id: listView": "ciInventoryList"
    },
    "pages/subpages/StorePage": {
        "text: qsTr(\"%1%2\").arg(": "ciReputation"
    },
    "pages/ProfilePage": {
        "text: \"Rate\"": "ciSubmitRating",
        "Accessible.name: qsTr(\"Positive rating\")": "ciPositive",
        "text: qsTr(\"Negative feedback(s): %1\")": "ciLastLine"
    },
    "components/MessageBox": {
        "property int editIndex: index": "ciPromptEdit"
    },
    "pages/HomePage": {
        "implicitWidth: 75": "ciBadge",
        "width: parent.width - 10; height: parent.height - 10": "ciRecent"
    },
    "components/CatalogGrid": {
        "text: qsTr(\" %1\").arg((starsRect.": "ciReviews"
    },
    "components/ThemeSwitch": {
        "id: foreground": "ciKnob"
    }
}


def tagged(source, anchors):
    lines = source.splitlines(keepends=True)
    for anchor, name in anchors.items():
        indices = [i for i, line in enumerate(lines) if line.lstrip().startswith(anchor)]
        if len(indices) != 1:
            raise ValueError((name, anchor, indices))
        i, = indices
        indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
        lines[i] = indent + 'objectName: "' + name + '"\n' + lines[i]
    return ''.join(lines)


if __name__ == '__main__':
    for component, anchors in TAGS.items():
        path = Path('qml', component + '.qml')
        path.write_text(tagged(path.read_text(), anchors))
