"""Guard the QML account entry points. Run from any directory, without Qt or a wallet."""

from pathlib import Path
import re
import unittest


repo = Path(__file__).resolve().parents[2]
page = (repo / 'qml/pages/MainPage.qml').read_text()
backend = (repo / 'src/gui/backend.cpp').read_text()
# Restrict checks to the active file and seed auth paths (keys and hardware are stubs).
start = backend.find('struct Backend::Account {')
if start < 0:
    start = backend.index('Backend::registerUser(')
account = backend[start:backend.index('Backend::loginWithKeys(')]


class AccountDispatch(unittest.TestCase):
    def test_connections_use_function_handlers(self):
        # "onFoo: {}" inside Connections logs a deprecation warning on Qt 5.15
        for name in ('qml/pages/MainPage.qml', 'qml/components/SettingsDialog.qml'):
            text = (repo / name).read_text()
            self.assertEqual(re.findall(r'^\s*on\w*(?:Finished|SyncStarted)\s*:', text, re.M), [], name)

    def test_no_waiting_on_the_job_we_just_started(self):
        self.assertEqual(re.findall(r'future_result\.get\(|\.detach\(|\.join\(', account), [])
        self.assertNotIn('Client::get_main_client()', account)

    def test_no_synchronous_wallet_or_daemon_work_in_main_page(self):
        code = re.sub(r'/\*.*?\*/', '', page, flags=re.S)
        code = re.sub(r'^\s*//.*', '', code, flags=re.M)
        calls = re.findall(r'(?:Backend\.(?:isWalletDaemonRunning|uploadImageToObject|saveAvatarImage)'
                           r'|Wallet\.(?:open|createRandomWallet|fileExists|getSeedList|daemonConnect|nodeConnect|'
                           r'isConnectedToDaemon|isDaemonSynced))\(', code)
        self.assertEqual(calls, [])

    def test_only_registration_needs_an_ipc_connection(self):
        jobs = account[account.index('Backend::runAccountAction('):account.index('Backend::generateWallet(')]
        self.assertIn('}, registration);', jobs)
        login = account[account.index('Backend::loginWithWalletFile('):account.index('Backend::startWalletSync(')]
        self.assertNotIn('DaemonIsNotConnected', login)

    def test_image_dimensions_come_from_the_hashed_bytes(self):
        upload = backend[backend.index('Backend::uploadImageToObject('):backend.index('Backend::getProductStarCount(')]
        self.assertIn('QImage::fromData(imageData)', upload)
        self.assertNotIn('QImage imageFile(fileName)', upload)

    def test_registration_uses_the_uploaded_bytes_after_the_reply(self):
        save = backend[backend.index('Backend::saveAvatarImage('):backend.index('Backend::saveProductThumbnail(')]
        self.assertIn('saveUploadedImage(image, userAccountKey, NEROSHOP_AVATAR_FOLDER_NAME)', save)
        self.assertIn('image.data', backend[backend.index('static bool saveUploadedImage('):backend.index('Backend::isSupportedImageDimension(')])

    def test_original_key_error_messages(self):
        for message in ['Failed to generate RSA key pair', 'Failed to save RSA key pair']:
            self.assertTrue(message in account, message)

    def test_no_synchronous_login_result_in_qml(self):
        calls = re.findall(r'=\s*Backend\.(?:loginWith\w+|registerUser)\(', page)
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
