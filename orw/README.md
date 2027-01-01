# neroshop 发货真窗口验收

把 `orw.tgz` 上传至一次性 Colab CPU 运行时，在本地磁盘执行以下单元格。

```bash
!tar xzf orw.tgz && bash orw/go.sh deps fetch monero external build driver test
```

已解压时也可用 `!bash orw/go.sh`。无参数和 `all` 会在工具齐全时并行安装依赖、取源码。显式列出的阶段按给定顺序运行。两种方式都只默认跑 **S、S-offline、S-escrow、A**。

适用 Ubuntu 24.04 x86_64、root、2 核、12 GB RAM，建议留 20 GB 本地空间。需要 apt、GitHub、Monero 下载站、创建临时用户和执行临时目录内的程序。无需 GPU、systemd 或嵌套容器。仅限无真实账户的一次性环境，运行时会安装系统包并尝试预留本机端口。不要分发测试二进制。

## 分阶段执行

源码来自 [testshop 的 feat/order-shipping](https://github.com/chenyiheng162-byte/testshop/tree/feat/order-shipping)，锁定 `bd67fa8aaf9c0d98c7eeb140281b47a56cdbae21`，父提交 `f498d7facb17c3a976c48a5b89814b69e718e6a3`。工作副本、ccache 和二进制保留在 `orw/.work/`。重新 fetch 会还原测试补丁涉及的八个源码文件，禁止在测试副本上做开发。订单 QML 保持原样。

| 参数 | 作用 |
|---|---|
| `deps` | 安装构建、Qt 5、Xvfb、Openbox、抓屏和二维码依赖 |
| `fetch` | 校验提交、父提交和 monero-cpp gitlink，取子模块，应用 regtest 补丁，校验并提取 Monero CLI 0.18.5.5 |
| `monero` | 静态构建 wallet 和 cryptonote_protocol |
| `external` | 生成 protobuf 并构建 monero-cpp 等依赖 |
| `build` | 构建并暂存 neroshopd、neroshop |
| `driver` | 构建 Qt 测试驱动和端口库，安装 Tor 替身 |
| `test` | 按表中默认顺序串行运行四场 |
| `S` | 直付一次付清、键盘发货、改号、收货、两轮重启 |
| `S-offline` | 买家离线期间发货，卖家离线期间收货，分别重开验证 |
| `S-escrow` | 2-of-3 存款后发货，验证不动款，再放款、核对到账 |
| `A` | 保留直付半款、尾款、标题和双端完整重启回归 |
| `B`、`C-refund`、`C-dispute`、`D` | 可单跑原放款、退款、争议裁决、互买与焦点场景，`C` 连跑两个 C 场景 |

已编译后可执行 `!bash orw/go.sh S` 或 `!bash orw/go.sh S-offline S-escrow`。只改 Python 时无需重编。改驱动后用 `!bash orw/go.sh driver test`，改补丁后用 `!bash orw/go.sh fetch build test`。同一工作目录禁止并发。

每次调用共用 149 分钟，超时后最多再给 45 秒清理。编译并行度为 2。四场各自限时 22、18、24、15 分钟，单场超时后最多再给 45 秒清理，仍受总时限约束。每场独立创建临时用户、家目录、链、钱包、进程和显示环境。用不同的应用端口偏移，基础 RPC 和 X 显示号在清理后复用。一场出错会继续下一场，整轮返回非零。全局超时会中止整轮。系统 OOM、强杀或笔记本断开可能留下进程，遇到端口冲突请换新运行时。

## 怎么看证据

每轮打印 `orw/out/<UTC时间>-<随机串>/`。检查本次的 `revision`、`times.log`、各阶段日志和场景目录。补丁 `regtest.diff` 在执行 fetch 的那轮。仅当请求的全部阶段通过才有 `PASS`，单跑的标记仅覆盖本次参数。

- 每场 `result.json` 中 `status` 是总结果，`results` 记录步骤、耗时与错误，`steps` 对应 `shots/`，`facts` 保存订单、卡片、数据库和资金证据。完整重启的进程号见 `restarts`。常规失败先看 `FAIL-*.png`、对应场景日志以及 GUI 和 daemon 日志。窗口创建前或超时强停时可能没有截图。
- S 使用矿工 RPC 向页面二维码地址一次转入 0.5 XMR。额外反向下一笔不付款的 Sunlamp 订单，使单角色时隐藏的 Purchases 标签可见。按订单 ID、角色、对方和内容标识定位目标卡。卖家点发货，QTest 向当前窗口逐键输入两行，用两次 Tab 验证 Go back、Send update 焦点，再发 Return。若回车未关窗，保留 `return` 失败，只在原按钮仍有焦点时尝试空格继续采证，整场仍失败。改号先核对预填值，再键入新两行并点击提交。
- 发货和改号后只读买家窗口的可见卡片，先等实显的状态和单号，再读后台快照。期间不点刷新、不切页。核对副标题、两种提醒计数、实际标签及感叹号、按钮高亮与背景。完成后单号默认折叠，点 Details 复核。每轮完整重启先让两端同时退出并查盘，再恢复登录验证。
- S-offline 等离线一端 GUI、neroshopd 都退出且端口释放，记录空桌面和旧 PID。对照两端落盘差异后才重开。S-escrow 复用 B 的开单、接受、备份、转账、确认、放款和分账核对。两场发货均通过键盘录入并点击 Send update。
- `*.db` 事实来自只读 SQLite。用买家 `client.sqlite3/my_order` 计算订单签名正文的摘要，再查两端 `escrow.db`。直付核对收款地址、收款额、锁定额和 `order_shipping` 的序号、两行文本与完成位。托管完成看 `escrow_session.phase=settled`、`done=1` 和放款结果，发货表的收货位始终为零。
- `*.funds` 用独立 wallet-rpc 副本读取两端总额、可用额、交易方向、金额和交易号，单位是 piconero。直付比较从解锁到最后重启，托管比较从存款确认到放款前。期间不挖块，要求链尖相同、交易池为空。放款后另查 `credits` 中卖家及仲裁者同笔到账与买家单次存款。
- 旧场景 B、D 各保留一项故意改坏界面的检查，结果见 `B.primary.rejected` 和 `D.focus.rejected`。D 还写 `focus.jsonl`。退款按新版 Refunded 和 Closed (1) 验证。

## 隔离与本地自检

两台 monerod 使用 fakechain、固定难度、回环地址和唯一对等节点。RPC 端口为 18081、28081，P2P 为 18180、28180。wallet-rpc 仅在 127.0.0.1:18090 无登录运行。卖家、买家、仲裁者用 Xvfb 111、112、113。Tor 替身只转发本轮本机 Unix 套接字，端口库拒绝外部 IP 连接。隔离措施限于测试进程。仅使用随机私链钱包，常规截图跳过密语页，分享前检查异常截图和日志。此套件不验证法币行情、公网、真实 Tor 或真实资金。

无 Qt 且已有目标源码时可在上级目录执行 `python3 -B orw/offline.py repo`。仅使用 Python 标准库、Bash 和本地源码。该命令检查函数名称、QML 锚点和四场模拟流程，临时 SQLite 表取自源码。模拟窗口与 RPC 不运行真实程序，不写窗口验收的 PASS。逐项文字和选择器对照见 [SELECTORS.md](SELECTORS.md)。
