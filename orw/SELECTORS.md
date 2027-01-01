# 窗口控件与源码对照

核对版本 `bd67fa8aaf9c0d98c7eeb140281b47a56cdbae21`。下文数字是这个提交里的行号。P 指 `qml/pages/`，S 指 `qml/pages/subpages/`，C 指 `qml/components/`，省略扩展名 `.qml`。驱动按 QML 上下文查 `id`，按 `objectName` 查 `obj`，按父链查 `card` 与 `tab`，`type` 匹配 Qt 类型名中的子串。源码可核对声明与绑定，实际焦点、渲染和时序仍要跑窗口。

## 登录、上架、搜索、下单

| 文件与行号 | 驱动定位或读取的值 |
|---|---|
| P/MainPage 698、883、915、964、1082、1220、777、1395、1417 | 注册依次用 `newUserButton`、`walletNameField`、`walletPasswordField`、`walletPasswordConfirmField`、`generateKeysButton`，助记词序号后是点和三个空格，再用 `walletPageNextButton`、`optNameField`、`registerButton` |
| P/MainPage 315、518、535、567 | 恢复登录依次用 `restoreFromSeedButton`、`seedInput`、`walletRestoreHeightField`、`loginButton` |
| C/NavigationalBar 69、104、190、256、277–279 | `walletButton`、`shopButton`、`ordersButton`、`cartButton`、`cartButtonText`。导航栏购物车本身文字为空，数量来自 `User.cartQuantity`，预期为 `1` |
| S/StorePage 24、327，C/TabBar 38–40 | `Inventory` 是模型生成的 Button，`addProductButton` 打开商品窗口 |
| C/ProductDialog 110、166、185–188、1461、1621–1654、1732 | `productNameField`、`productPriceField`、`currencyBox` 的 `XMR`、`productDescriptionEdit`、`chooseFileButton`、`listProductButton`。选图后是 Qt 文件对话框，`fileNameEdit` 和 Open 按钮由 Qt Widgets 提供 |
| C/ProductDialog 865–867、947–949、966、1045–1047、1065、1145–1147、1166、1259–1260 | CheckBox 的 `modelData.name` 分别为付款方式 `Finalize` 或 `Escrow`，币种 `Monero`，交付方式 `Shipping`，配送方式 `Standard` |
| C/SearchBar 26、43，P/CatalogPage 54，C/CatalogGrid 65、189，C/CatalogList 47 | `searchField`、`searchButton`，搜索结果格式包含 `(Results: %3)`，单条为 `(Results: 1)`。点击 `productImage`，网格的商品名来自 `modelData.product_name` |
| P/ProductPage 382–386，P/CartPage 13 | `Add to cart` 位于商品页，`checkout` 保持小写 |
| P/OrderCheckoutPage 19、68、74–89、168–171、220–228 | 托管用 RadioButton `Escrow with an arbiter`，直付用 `riskAccepted` 的 `I trust this seller and accept the risk`。提交 `Place order` 后标题为 `Order placed.` |
| S/WalletPage 127、375、417、521–524、556–562，C/MessageBox 21、214–218 | `Send` 页的 `addressField`、`amountField`、`sendButton` 和 `Transfer`。如果出现 `Please enter your wallet password`，内存恢复钱包选择 `OK` |

## 列表、付款、标题与焦点

| 文件与行号 | 定位与预期 |
|---|---|
| S/OrdersPage 63–83、1193–1206，C/OrderCard 11 | `orderCard` 用 `cardKey` 区分，买家为 `buyer:<id>:<content_id>`，卖家为 `seller:<id>@<buyer>:<content_id>`。仲裁者以 `arbiter:` 开头 |
| S/OrdersPage 93–127、942–956、980–989、1025–1055、1066–1085、1162 | `ordersList`、`ordersSubtitle`、`refreshButton`。角色标签 `roleTab_buyer` 和 `roleTab_seller`，D 和 S 中为 `Purchases (1)`、`Sales (1)`，有提醒时出现 `!`。S 另下反向未付单以显示标签。只有一个角色时角色栏隐藏，需要查 `roleCounts.buyer.attention`、`filterCounts.action` 及副标题 `1 order`、`1 needs attention`。分类标签 `filterTab_all`、`filterTab_active`、`filterTab_completed`、`filterTab_cancelled`，对应 `All`、`Active`、`Completed`、`Closed` 和括号内数量 |
| C/OrderCard 156–159、210、224、236、271、281，S/OrdersPage 524–534、559–586、1212–1221 | `badgeLabel` 为 id。其余按 obj 查 `orderTitle`、`orderSubline`、`orderHeadline`、`moneroIcon`、`orderAmount`。标题取首件商品名，副行含对方名字和 `…` 加地址末六位，仲裁端为 `Buyer …` 加末六位，金额为 `0.5 XMR` |
| C/ListingThumbnail 10、36–44，C/OrderCard 190–201 | `img` 为 Image，确认卖方加载成功，买方预期空框 `No photo` |
| C/OrderCard 460–479、502、517、546，S/OrdersPage 368、501–523 | `detailsButton` 的 `Details` 或 `Hide details`、`detailsDrawer`、`Items` 和商品名，仲裁详情 `Buyer ` 加完整地址。D 跟踪实例、展开状态、键盘焦点和 `ordersList` 的 `contentY - originY` |
| C/EscrowPayment 27、51–60、77–83，S/OrdersPage 269、327、1233–1236 | `paymentAddress`、`paymentQr` 的 `image://wallet_qr/` 加地址，`Copy address`、`Copy amount` 与 `Send exactly %1 XMR once.`。复制后短暂显示 `Copied` |
| S/OrdersPage 233–249、481–493 | 直付未付时买卖双方依次为 `Payment address ready. Check with the seller before you pay.` 和 `No payment received.`，半款为 `Received 0.25 XMR. 0.25 XMR left.` 和 `Partial payment received.`，前两档徽章为 `Action needed` 和 `In progress`。付清解锁为 `Paid in full.` 和 `Paid in full and unlocked.`，徽章为 `Paid` 和 `Ready to ship`。此处 `In progress` 是卡片徽章，分类标签已为 `Active` |

## 发货、确认和托管

| 文件与行号 | 定位与预期 |
|---|---|
| S/OrdersPage 385–398、616–635、766–769、846、854–934 | `Mark as shipped` 和 `Edit tracking` 的提示 `Tracking (optional). Only the buyer can read this update.` 绑定到 `confirmText`。编辑框 `trackingEditor` 同时有 id 和 obj，提示 `Carrier and tracking number`，限制 `Up to 512 bytes.`。Tab 顺序为编辑框、`goBack`（`Go back`）、`Send update`。收货 `I received it` 的提示为 `Did your order arrive? Payment is complete. This only tells the seller you received it.`，按钮为 `Confirm receipt` |
| S/OrdersPage 222–228、313–315、451、473、479–480、1240，C/OrderCard 371–395 | 未发货时直付买家支付后的备注为 `No shipping update yet. Older apps can’t send one.`（326）。直付 `Shipped` 的买卖双方标题分别为 `Confirm once your order arrives.` 和 `Waiting for the buyer to confirm delivery.`。待回执时有 `No reply from the buyer’s app yet.` 或 `No reply from the seller’s app yet.`。直付 `Completed` 后分别为 `You confirmed delivery.` 和 `The buyer confirmed delivery.`。只读 `orderTracking` 在已发货或展开详情时才显示 |
| S/OrdersPage 403–430、703、745、1216 | `Escrow · 2-of-3`，`Open escrow (experimental)`、`Accept`、`Back up to see the address`、`Back up`、`backupText`、`I saved it`。备份密语页跳过正常截图 |
| S/OrdersPage 275–280、415–423、474–485 | 存款确认后卖家 `Ready to ship` 和 `Payment is in escrow. You can ship the order.`，买家 `In escrow` 和 `Release payment only after your order arrives.`。托管已发货时卖家为 `Waiting for the buyer to release payment.`。买家仍可 `Approve release`。其余路径有 `Refund buyer`、`Open dispute`、`Dispute`、`Rule for seller`、`Confirm` |
| S/OrdersPage 772–796、846、917–921 | 托管 `confirmText` 分支逐项匹配 `Open escrow for 0.5 XMR?`、`Accept escrow for 0.5 XMR?`、`to the seller, minus the network fee?`、`Refund the buyer?`、`Open a dispute?`、`Rule for the seller?`、`You can’t undo this.`。托管决定按钮为 `Yes, do it` |
| S/OrdersPage 283、444–448、471–473，`src/gui/user_manager.cpp` 573–590，`src/core/market/escrow_session_adapter.cpp` 61–65 和 `escrow_text.hpp` 14–17 | `Release to the seller` 和 `Ruling for the seller` 对应 `Completed` 与 `Completed (1)`。新版 `Refund to the buyer` 对应 `refunded` 为真、`Refunded` 与 `Closed (1)` |
| C/OrderCard 448–454，C/EscrowButton 4–30 | 操作按钮来自 `model.text`、`model.primary`。移开指针后，非主按钮未按下、未选中时 `highlighted` 为假且 `background.color.a` 为零 |

`src/gui/wallet_manager.hpp` 24–25、57、75、81 声明余额属性、`getPrimaryAddress()`、`nodeConnect()` 和 `isSynced()`。`src/gui/user_manager.hpp` 71、78、81 声明 `getOrders()`、`isEscrowEnabled()` 和 `getEscrows()`。程序自带的 `tests/escrow_ui/keyboard_test.py` 75–103 核对了两次 Tab，但提交使用空格。发货按钮的回车提交必须在目标 Qt 环境实测。
