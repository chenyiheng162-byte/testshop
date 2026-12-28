// Run both QML pickers without loading a window or decoding any images.
const fs = require('fs')
const base = __dirname + '/../../qml/'
const qsTr = s => s
const currentFile = 'file:///photo.jpg'
const Backend = {urlToLocalFile: s => s, imageFileInfo: () => ({error: 'Too large'})}
const messageBox = {open() { this.opened = true }}
const index = 0
const avatarImage = {}
const productImageRepeater = {itemAt: () => ({children: [{children: [avatarImage]}]})}
let failures = 0
for (const [path, id] of [['pages/MainPage','avatarImageFileDialog'], ['components/ProductDialog','productImageFileDialog']]) {
    const text = fs.readFileSync(base + path + '.qml', 'utf8')
    const body = text.slice(text.indexOf('id: ' + id)).match(/onAccepted:\s*(\{[\s\S]*?\n\s*\}(?=\s*\})|[^\n]+)/)[1]
    const pick = eval('(() => ' + (body.startsWith('{') ? body : '{' + body + '}') + ')')
    avatarImage.source = 'existing'
    messageBox.opened = false
    Backend.imageFileInfo = () => ({error: 'Too large'})
    pick()
    if (!messageBox.opened || avatarImage.source !== 'existing') { console.error('FAIL rejected', id); failures++ }
    Backend.imageFileInfo = () => ({width: 10, height: 10, size: 500})
    pick()
    if (avatarImage.source !== currentFile) { console.error('FAIL accepted', id); failures++ }
}
process.exitCode = failures ? 1 : 0
