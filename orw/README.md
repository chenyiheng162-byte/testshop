# neroshop 真窗口验收

目标为 [testshop 的 check/r416](https://github.com/chenyiheng162-byte/testshop/tree/check/r416)，固定提交 `c336bbba42b69d4972d50596f35cefe0176e8418`。只在一次性 Ubuntu 24.04 x86_64 主机用 root 跑，使用 Qt 5.15、Xvfb、Openbox 和软件渲染。建议至少 2 核、12 GB 内存、20 GB 本地磁盘，并允许创建用户和在临时目录执行程序。安装、取源码和首次构建需要网络。只用测试账户和私链资金，禁止发布这些二进制文件。

在包含 `orw/` 的目录执行。首次或从旧版切换时运行全部阶段。

```bash
bash orw/go.sh deps fetch monero external build driver test
```

无参数或 `all` 在工具齐备时并行执行 deps 和 fetch。显式列出的阶段按顺序执行。复用构建时先确认应用和驱动都已更新。以下命令分别跑六场、只跑两场、重编驱动后跑一场。

```bash
bash orw/go.sh test
bash orw/go.sh M E
bash orw/go.sh driver S-offline
```

| 阶段 | 作用 |
|---|---|
| `deps` | 安装构建工具、Qt 5 开发包和运行库、QML 模块、X11、ImageMagick 与 zbar。用 pkg-config 检查 Widgets、Quick、Qml、Network、Concurrent、Test |
| `fetch` | 检查提交、父提交和 monero-cpp gitlink，取子模块，应用私链补丁，校验 Monero CLI 0.18.5.5 的 SHA-256 |
| `monero`、`external` | 静态构建 wallet 和 cryptonote_protocol，生成 protobuf，构建 monero-cpp 等依赖 |
| `build`、`driver` | 构建 neroshopd、neroshop、Qt 驱动、端口映射库，安装本机 Tor 替身 |
| `test` | 依次执行下表六场。单场失败继续下一场，整轮返回非零 |

工作副本、ccache 和程序在 `orw/.work/`。fetch 会还原测试补丁涉及的八个文件，切到指定提交后重新打补丁。不要在测试副本上开发。只改 Python 可直接运行 test。改补丁后重新执行 fetch、build、driver。一个工作目录同时只运行一轮。

## 六场与时限

| 场景 | 上限 | 关键步骤 |
|---|---:|---|
| S | 38 分钟 | 直付 0.5 XMR，反向下未付单以显示真实角色标签，键盘发货、改号、重启、确认收货、再重启 |
| S-offline | 28 分钟 | 买家离线时发货，买家重开后让卖家离线，确认收货并请求商品图，卖家重开后验证完成 |
| S-escrow | 25 分钟 | 2-of-3 开单、接受、备份、存款、发货、不动款、放款、核对分账 |
| A | 26 分钟 | 0.25 XMR 半款和尾款，核对收款、标题和照片，双端完整重启 |
| M | 18 分钟 | 两店各一件，改库存触发复核，再提交拆成两单。另一个买家只向第一店下单，验证订单和地址隔离 |
| E | 12 分钟 | 关闭托管时只可直付，打开设置开关，重登后核对三种选择。全程不发单 |

所有阶段共用 169 分钟，到期最多再给 45 秒清理。各场另有表中上限及最多 45 秒清理，受总时限约束。完整关窗后等待每个 neroshopd 正常退出的上限为 600 秒。系统强杀、整轮超时或主机中断可能来不及清理。另保留 B、C-refund、C-dispute、D 单跑入口和 C 组合入口。

## 验收与证据

每轮打印 `orw/out/<UTC时间>-<随机串>/`。先看 `revision`、`times.log` 和 `<场景>.log`。fetch 保存 `regtest.diff`。每场子目录内有 `result.json`、`shots/`、GUI、daemon 和钱包日志。只有本次请求的全部阶段成功才写整轮 `PASS`。失败先看 `results`、`FAIL-*.png` 和 `failed_photos`。进程未启动或被强杀时可能没有截图。

- `steps` 对应截图，`restarts` 保存完整重启前后的 PID，`endpoints` 记录本场端口和显示号。每场使用独立用户、家目录、钱包、链、回环端口、X 显示号和 Unix 套接字。两台 monerod 使用 fakechain，钱包 RPC 仅监听回环地址。Tor 替身只转发本轮本机服务，测试进程使用端口库限制外连。
- `facts` 的 `input.*` 和 `shipping.*` 可对照 QTest 逐键填写的虚构地址与卖家卡片四行正文。收货地址只从卖家订单解密。按角色、对方、订单 ID 和内容标识定位卡片，检查默认假地址、串单和裁切。
- 卖家上传带随机纹理的测试 PNG。买家商品页核对清单与尺寸，商品页和订单卡都核对 Qt 加载状态、截图中心 16×16 像素的 RGB 均值和商品键。每通道误差上限为 8。照片失败会保留证据，尽可能继续发货和资金检查，最终判失败。当前提交的买家订单卡可能仍显示 `No photo`。
- S 用两次 Tab 核对焦点，再按 Return 发货。回车无效时只在原按钮仍有焦点时尝试空格继续采证，保留失败。改号核对预填后输入两行并点击提交。发货和改号后等待买家实显更新，不刷新、不切页。核对副标题、提醒计数、角色标签、感叹号、按钮样式与详情折叠。
- `*.db` 来自只读 SQLite。用买家订单签名正文的摘要查询两端发货记录，核对序号、单号和完成位。托管收货位始终为零。用独立 wallet-rpc 副本对比 `*.funds` 中的余额和交易明细，发货期间链尖不变、交易池为空。放款后检查 `credits` 中的金额与交易号。金额单位为 piconero。
- 常规截图跳过助记词和备份页。异常截图和日志分享前须检查敏感信息。

## 离线自检

有目标源码时可在上级目录运行，无须 Qt 或网络。需要 Python 3.9+、Bash 及本地 Git 仓库对应的 Git 程序。

```bash
python3 -B orw/offline.py repo
```

脚本在当前目录创建临时副本，检查补丁、选择器、语法和调度，使用假窗口、模拟 RPC、实际 PNG 测试数据及源码中的 SQLite 表结构演练六场和故障分支。它不会生成真实窗口验收的 PASS。逐项定位见 [SELECTORS.md](SELECTORS.md)。
