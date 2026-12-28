"""Give anonymous or ambiguous visual items stable names in BOTH disposable builds."""
from pathlib import Path

# All anchors occur inside the actual item, never on a Popup, Window or Repeater.
TAGS = {
    "components/ComboBox": {
        "text: control.textRole": "ciChoice"
    },
    "components/ProductDialog": {
        "id: currencyBox": "ciCurrency",
        "id: productLocationBox": "ciLocation",
        "anchors.centerIn: parent // This is not necessary since the image": "ciPreview"
    },
    "components/InventoryTable": {
        "Accessible.name: qsTr(\"Select %1\")": "ciSelect",
        "id: editIcon": "ciEdit",
        "id: quantityField": "ciStock",
        "id: removeButton": "ciRemove",
        "id: saveQuantityButton": "ciSave"
    },
    "pages/subpages/StorePage": {
        "id: showOutOfStockProductsBox": "ciShowAll"
    },
    "pages/ProfilePage": {
        "text: \"Rate\"": "ciSubmitRating",
        "text: \"Send\"": "ciSubmitMessage",
        "Accessible.name: qsTr(\"Positive rating\")": "ciPositive"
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
