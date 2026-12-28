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
const productImageFileDialog = {file: currentFile}
const photoPreview = {}
productImageRepeater.preparing = 0
Backend.prepareProductImage = (file, slot) => {
    if (file !== currentFile || slot !== index) throw Error('Wrong photo request')
    return 'request'
}
let failures = 0
for (const [path, id] of [['pages/MainPage','avatarImageFileDialog'], ['components/ProductDialog','productImageFileDialog']]) {
    const text = fs.readFileSync(base + path + '.qml', 'utf8')
    const body = text.slice(text.indexOf('id: ' + id)).match(/onAccepted:\s*(\{[\s\S]*?\n\s*\}(?=\s*\})|[^\n]+)/)[1]
    const pick = eval('(() => ' + (body.startsWith('{') ? body : '{' + body + '}') + ')')
    if (body.includes('prepareProductImage')) {
        const readyBody = text.match(/function onProductImageReady\(token, photo\) (\{[\s\S]*?\n +\})(?=\n +\})/)[1]
        const ready = eval('((token, photo) => ' + readyBody + ')')
        photoPreview.prepared = {preview: 'existing'}
        messageBox.opened = false
        pick()
        ready('old', {preview: 'stale'})
        if (photoPreview.prepared.preview !== 'existing' || productImageRepeater.preparing !== 1) failures++
        ready('request', {})
        if (!messageBox.opened || photoPreview.prepared.preview !== 'existing') failures++
        pick()
        ready('request', {preview: 'accepted'})
        if (photoPreview.prepared.preview !== 'accepted' || productImageRepeater.preparing !== 0) failures++
        continue
    }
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
