# 窗口控件与源码对照

核对版本 `c336bbba42b69d4972d50596f35cefe0176e8418`。下文数字是这个提交里的行号。P 指 `qml/pages/`，S 指 `qml/pages/subpages/`，C 指 `qml/components/`，省略扩展名 `.qml`。驱动按 QML 上下文查 `id`，按 `objectName` 查 `obj`，按父链查 `card` 与 `tab`，`type` 匹配 Qt 类型名中的子串。源码可核对声明与绑定，实际焦点、渲染和时序仍要跑窗口。

## 登录、上架、搜索、下单

| 文件与行号 | 驱动定位或读取的值 |
|---|---|
| P/MainPage 657、842、874、923、1041、1179、736、1362、1384 | 注册依次用 `newUserButton`、`walletNameField`、`walletPasswordField`、`walletPasswordConfirmField`、`generateKeysButton`，助记词序号后是点和三个空格，再用 `walletPageNextButton`、`optNameField`、`registerButton` |
| P/MainPage 274、477、494、526 | 恢复登录依次用 `restoreFromSeedButton`、`seedInput`、`walletRestoreHeightField`、`loginButton` |
| C/NavigationalBar 69、104、190、256、277–279 | `walletButton`、`shopButton`、`ordersButton`、`cartButton`、`cartButtonText`。导航栏购物车本身文字为空，数量来自 `User.cartQuantity`，单件为 `1`，M 第二件后为 `2`，提交成功后为 `0` |
| S/StorePage 24、327，C/TabBar 38–40 | `Inventory` 是模型生成的 Button，`addProductButton` 打开商品窗口 |
| C/ProductDialog 110、166、185–188、241、1461、1621–1654、1732 | `productNameField`、`productPriceField`、`currencyBox` 的 `XMR`、`productQuantityField`、`productDescriptionEdit`、`chooseFileButton`、`listProductButton`。选图后是 Qt 文件对话框，`fileNameEdit` 和 Open 按钮由 Qt Widgets 提供 |
| C/ProductDialog 865–867、947–949、966、1045–1047、1065、1145–1147、1166、1259–1260 | CheckBox 的 `modelData.name` 分别为付款方式 `Finalize`、`Escrow`、`Multisig`，币种 `Monero`，交付方式 `Shipping`，配送方式 `Standard` |
| C/SearchBar 26、43，P/CatalogPage 54，C/CatalogGrid 65、189，C/CatalogList 47 | `searchField`、`searchButton`，搜索结果格式包含 `(Results: %3)`，单条为 `(Results: 1)`。点击 `productImage`，网格的商品名来自 `modelData.product_name` |
| P/ProductPage 179–190、202–209、305–312，C/ActionButton 6 | 在 `productTitleText` 核对名称，在 `productGallery` 读 `listingKey`，等待可点击的 Button `Add to cart` |
| C/ProductGallery 33–46，C/ListingThumbnail 7–25、42–64，C/ListingImage 9–18、22–35 | 单图画廊中检查 `image://listing/<key>/<digest>.png/<size>:524288:<digest>/cover`。驱动用 `scope` 限定祖先，`listingImage` 选提供 source、status 的图片，读取 sourceSize、屏幕坐标和裁切范围 |
| P/CartPage 330–331、400–424，C/CartItemRow 7、72–85，C/CartSummary 40–41、113–116 | `cartList`、`cartItemRow`、以商品名为 text 的链接按钮、`1 order` 或 `2 orders (by seller)`，再点 `Proceed to Checkout` |
| P/OrderCheckoutPage 162–227、231–259、411–425、442–490，C/CheckoutSummary 104、139 | 从 `checkoutScroll` 读 `page.summary.issue`、`total`、`reviewed`，核对摘要商品名。重复生成的 TextField 都有 `id: editor`，再用 `objectName` 区分 `name`、`address`、`city`、`zip_code`、`country`。选填的 `apt_number`、`state` 为空 |
| P/OrderCheckoutPage 19–27、44–46、128–135、515–537、583–592、632–639，C/RadioButton 4 | 开启托管后 `payment0`、`payment1`、`payment2` 对应 `Escrow with an arbiter`、`Escrow without an arbiter`、`Pay the seller directly`，多店直付为 `Pay the sellers directly`。关闭时无单选控件，核对 option 2。直付用 `riskAccepted` 的 `I trust this seller and accept the risk` 或复数 `I trust these sellers and accept the risk`。2-of-3 隐藏勾选框 |
| P/OrderCheckoutPage 261–269、293–330、378、716–738、781–791，C/NoticeBanner 10、42 | `placeOrder` 的 `Place order` 或 `Place orders`。成功为 `Order placed.` 或 `2 orders placed.`。M 首次提交要显示 `checkoutFeedback` 的 `Your orders changed. Check the highlighted items, then click Place orders again.` 及 `Stock 3 → 2` |
| C/InventoryTable 286、328–350、397 | 在第二家 Inventory 点 `editIcon`，给 `quantityField` 键入 2，点 `saveQuantityButton` 的 `Save` |
| qml/main.qml 231，C/SettingsDialog 395–396、2104–2119，P/OrderCheckoutPage 583–592 | E 核对 `escrowOffHint` 包含 `Escrow is turned off` 和仅可直付的说明。点 `settingsButton`、`Escrow` TabButton 和 `escrowSwitch`，检查保存与重登后的可选项 |
| S/WalletPage 128、413、456、561–565、595–633，C/MessageBox 21、214–218 | `Send` 页的 `addressField`、`amountField`、`sendButton` 和 `Transfer`。如果出现 `Please enter your wallet password`，内存恢复钱包选择 `OK` |

## 列表、付款、标题与焦点

| 文件与行号 | 定位与预期 |
|---|---|
| S/OrdersPage 63–83、1193–1206，C/OrderCard 11 | `orderCard` 用 `cardKey` 区分，买家为 `buyer:<id>:<content_id>`，卖家为 `seller:<id>@<buyer>:<content_id>`。仲裁者以 `arbiter:` 开头 |
| S/OrdersPage 93–127、942–956、980–989、1025–1055、1066–1085、1162 | `ordersList`、`ordersSubtitle`、`refreshButton`。角色标签 `roleTab_buyer` 和 `roleTab_seller`，D 和 S 中为 `Purchases (1)`、`Sales (1)`，有提醒时出现 `!`。S 另下反向未付单以显示标签。只有一个角色时角色栏隐藏，需要查 `roleCounts.buyer.attention`、`filterCounts.action` 及副标题 `1 order`、`1 needs attention`。分类标签 `filterTab_all`、`filterTab_active`、`filterTab_completed`、`filterTab_cancelled`，对应 `All`、`Active`、`Completed`、`Closed` 和括号内数量 |
| C/OrderCard 156–159、210、224、236、271、281，S/OrdersPage 524–534、559–586、1212–1221 | `badgeLabel` 为 id。其余按 obj 查 `orderTitle`、`orderSubline`、`orderHeadline`、`moneroIcon`、`orderAmount`。标题取首件商品名，副行含对方名字和 `…` 加地址末六位，仲裁端为 `Buyer …` 加末六位，金额为 `0.5 XMR` 或 M 第二店的 `0.75 XMR` |
| C/ListingThumbnail 7–25、42–64、66–108，C/OrderCard 190–201，S/OrdersPage 1212 | 以 `cardKey` 和 `orderPhoto` 双重限定照片。要求图像加载成功且像素颜色正确，拒绝 `No photo`。当前订单卡只绑定 imageName 与 listingKey，可能暴露本地查询路径的问题 |
| S/OrdersPage 545–558、1201、1237–1239，C/OrderCard 331–366 | 卖家卡片 `TextEdit` 只读且完整可见，四行依次为姓名、街道、城市加英文逗号空格及邮编、国家。未自动展开时用本卡 `detailsButton` 展开并还原。核对 `getOrders()` 和卡片文本中没有旧占位或无关买家地址 |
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

`src/gui/wallet_manager.hpp` 29、61、79、85 声明余额属性、`getPrimaryAddress()`、`nodeConnect()` 和 `isSynced()`。`src/gui/user_manager.hpp` 32、70、73、80–81、83 声明 `cartQuantity`、`checkout()`、`getOrders()`、`isEscrowEnabled()`、`isEscrowActive()` 和 `getEscrows()`。程序自带的 `tests/escrow_ui/keyboard_test.py` 75–103 核对了两次 Tab，但提交使用空格。发货按钮的回车提交必须在目标 Qt 环境实测。

[contracts.py](contracts.py) 逐个指定 QML 文件和声明，检查 qml.qrc、固定 id 和 objectName、模型生成的名称与文本模板，并从 flows.py 和 lab.py 反查选择器。Qt Widgets 文件对话框、动态订单键、运行时文本和视觉几何仍要由真窗口验证。
