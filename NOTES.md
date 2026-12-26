> **复查更正（2026-12-26 11:1x UTC）**
> - `claude/ns-1226-370-windows` 里提交了没解完的冲突标记（sam_client.cpp），**不要用**；改用 `claude/ns-1226-370-windows-r2`。
> - replies / haveno 请用 `claude/ns-replies-v2`、`claude/ns-haveno-price-v2`（旧分支有提交的提交者是默认身份）。
> - 上游 main 已是 5ea9b01。
> - #372 × reservation 的冲突已解：`claude/ns-1226-reservation-r2`（#372 + reservation）。
> - debounce 已做离屏组件测试（打桩，不是整个界面）：备稿打字 6 个字符只查 1 次，main 每个字符查一次。
> - readme：v0.0.3 归档的目录名、文件名、apt 包名已核对；AppImage 没实际启动。
> 详情见 cloud-relay 分支 claude/review-1226 的 REVIEW.md。

# neroshop 备稿核查（2026-12-26 UTC，云端无人值守）

## 结论
- **建议第一份送：`claude/ns-1226-keepport`（`8a4b944`）**——1 个文件、+7/-3，改动前后都复现过，和 #370/#371/#372 及其他备稿都能干净合。
- 如果只在任务点名的五类备稿里选（不算 keepport）：第一份是 `claude/ns-1226-replies`。
- 维护者一次只看一个，上游已开着 #370/#371/#372，这份等他有空再送。本次没开 PR、没在上游留言。

上游基线：upstream/main = `b2cea8fe`（任务里写的 `b7f384b3` 之后又合了 #373/#374；收尾前复查过没有再动）。

## 版本对应（取最新最完整的一份）
| 旧备稿 | 采用 | 理由 |
|---|---|---|
| nf/s4-windows | nf/y1-b-windows | 基于 b7f384b，已解 #369 冲突（旧版今天合 main 仍在 sam_client.cpp 冲突） |
| nf/p2-known-peers-5 | nf/y1-b-peers | range-diff 只差署名行 |
| nf/p3-haveno-price | nf/y1-b-haveno | 同上 |
| nf/s3-appimage | nf/y1-b-readme | 去掉了 lab 脚本和 CI 文件 |
| nf/s2-index | nf/y1-b-keep / -replies / -debounce | s2-index 只是实验目录(lab-s2i)，正式改动在这三份 |
另有 nf/y1-b-keepport、nf/y1-b-reservation。

## 合并/变基
- #370、#371、#372 单独、两两、三个一起合到 main：全部干净。
- 9 份 y1-b 变基到 main：全部干净，range-diff 全是 `=`。9 份两两合并也全部干净。
- #370 × windows：`node.cpp` 的 run_tor() 断开连接处冲突。取舍：用 #370 一侧（不手动关 fd，交给 ~Socks5Client()，其中已是 close_socket，Windows 行为保留）。
  **文本解完还编不过**：#370 的 `std::signal(SIGPIPE, SIG_IGN)` 在 Windows 没有定义。叠加分支里加了 `#if defined(SIGPIPE)`。
- #372 × reservation：`tests/CMakeLists.txt` 冲突（两边在同一处加测试，都保留即可；本次没推解好的版本）。
- #370/#371 × 其余备稿、#372 × 其余备稿：干净。

## 结果表
编译环境：Ubuntu 24.04、gcc 13、CMake、Qt5、`-DNEROSHOP_BUILD_TESTS=ON`。"整套"= neroshop、neroshopd、测试目标全部编过、0 error。
"单测"= encrypt_decrypt、sign_verify、sign_verify_yuriio147、utility、uuid 五个，各 3 次；"SAM"= tests/sam_client_regression.py 和 sam_control_regression.py，各 3 次。escrow_test（会建钱包）和 gui_qt_test（要显示器）没跑。

| 分支（claude/ns-1226-） | 提交 | 合 main | 编译 | 单测 / SAM | 专项验证 |
|---|---|---|---|---|---|
| 对照 upstream/main | b2cea8fe | — | 整套 | 3/3 / 3/3 | 见各行 |
| 对照 #370+#371+#372 | 本地合并未推 | 干净 | 整套 | 3/3 / 3/3 | search_query_test 3/3 |
| keepport | 8a4b944 | 干净 | 整套 | 3/3 / 3/3 | 重启场景：main 选 50882（3/3 错），改后 50881（3/3 对）；50881 被占时换 50882（3/3） |
| replies | 1750b12 | 干净 | 整套 | 3/3 / 3/3 | 假 daemon 复现：迟到回复、20000 字节回复，main 3/3 失败，改后 3/3 通过 |
| debounce | 8a840ea | 干净 | 整套 | 3/3 / 3/3 | 只过了 qmllint，没实际点界面 |
| readme | 0acd96b | 干净 | 整套 | 3/3 / 3/3 | v0.0.3 资产文件名与 releases 页一致；安装命令本次没重跑 |
| peers | 0d2f311 | 干净 | 整套 | 3/3 / 3/3 | peer_store_test 3/3；known_peers_test（本机脚本模拟 SAM）9/9 ×3；对照 main 2/9 ×3 |
| peers + 三个 PR | 本地合并未推 | 干净 | neroshopd | — | known_peers_test 10/10 ×3 |
| keep | b537ae8 | 干净 | 整套 | 3/3 / 3/3 | 没有行为测试 |
| haveno | b35ab37 | 干净 | 整套 | 3/3 / 3/3 | haveno_price_test（手工编，离线）18/18 ×3；qmllint 过 |
| windows | 74240dc | 干净 | Linux 整套 | 3/3 / 3/3 | MinGW 只做语法检查：sam_client、socks5_client、tor_manager、client、server、node.cpp 通过；**没在 Windows 上编译、链接、运行** |
| 370-windows（#370 + windows + 修复） | dfaae82 | #370 上解过冲突 | 仅语法检查 | 没跑 | MinGW：node.cpp、socks5_client、daemon/main 通过 |
| reservation | 2b455f4 | 干净（与 #372 冲突） | 整套 | 3/3 / 3/3 | reservation_test 3/3（2066 项 0 失败） |

注：没有任何验证连过真实 Tor/I2P 或真实钱包。

## 合并前该改
**keepport**：没有阻塞项。PR 里要写明只做过本机回环测试，没在真实 Tor 上验证。
**replies**
- 把 tid 塞进 `error.data`（协议里 error 没有 tid 字段）。现在全仓库只在 DebugString 里打印它，但要在 PR 里明说，维护者可能想改 proto。
- 仓库里没有带测试（本次的复现程序在沙箱里，没提交）。
**debounce**：没实际界面验证。
**readme**：送之前在干净的 24.04 上照着命令走一遍。
**keep**
- 一次查不到就缓存 1 分钟"没有"，卖家刚回来时用户要等（收到它的 map 会立刻清掉）。
- "失败 10 次才允许删索引"是策略改动，需要维护者认可；计数只在内存里。
**haveno**
- `haveno.cpp` 末尾有空的 `#else #endif`。
- `haveno_price_test.cpp` 只加了源文件到 tests/CMakeLists，没有加测试目标，只能手工编。
- 提交说明写"别的来源不受影响"不够准确：Automatic 模式下其他来源都查不到时，会新增一次对 haveno.markets 的明网请求。
**peers**
- 默认把连过的节点地址存盘（隐私取舍），关闭开关只在 neroshopd 命令行（`--no-peer-list`），GUI 里没有。PR 里要说清。
- 节点多数离线时 join() 最多要等 20 个 ping 超时。
**windows**
- 和 #370 谁后合，谁就要带上 SIGPIPE 保护；建议直接用 370-windows 分支，等 #370 合了再变基。
- 新增的 CI（打 tag 时跑）里用 sed 改了 monero 源码，要在 PR 里说明。
- 改动大（21 个文件），需要在真实 Windows 上再跑一遍才能送。
**reservation**：还没有任何调用方（1066 行），现在不建议送。

## 已开 PR 的观察
- #370：正文里 "`main` is 9192c13" 已过时（现在是 b2cea8fe）。
- #371：正文写明 "Old main" 是 9192c13、和 main(#369)/#370 能干净合，今天核实仍成立。
- 没发现和 #369 重复的改动。

## 以后再说
- #370：send_tor_reply 在持有 tor_peers_mutex 时做阻塞发送（超时 30 秒），现有复用连接的发送路径也是如此；std::signal 放在 main() 里更合适。
- #371：announce_log 只增不减、同一 key 会重复发（来源只有本机 IPC 写入，量小）。
- #372：NEROSHOP_MAX_SEARCH_WORDS 放在头文件而不是 neroshop_config.hpp。
- replies：Client 重连时不清 received 缓冲；不过现有 reconnect() 本来就不重置 sockfd、连不上，属于原有问题。
- keepport：macOS 上 SO_REUSEADDR 语义不同，没验证。
- 仓库：`external/curl` 是没有 .gitmodules 条目的 gitlink，`git submodule update --init` 会整批失败（README 的 --recurse-submodules 也会报错）。

## 建议顺序
1. keepport——最小、后果明确（重启太快节点就没人连得上）、前后对照清楚。
2. replies——界面拿错回复，影响大；改动集中但要解释 tid 的做法。
3. debounce——很小；先点一下界面。
4. readme——纯文档；先照着走一遍。
5. peers——价值高、测试最充分，但 556 行且有隐私取舍，等 #370/#371 合了再送。
6. keep——策略改动，适合在 #371 之后。
7. haveno——先补上面三处。
8. windows——等 #370 合，并在真机验证。
9. reservation——等有调用方。

## 第一份的 PR 草稿（分支 claude/ns-1226-keepport）
标题：
```
keep the same port after a quick restart
```
正文：
```
If neroshopd is restarted within about a minute, connections from the previous run are still in
TIME_WAIT, the port check fails for 50881 and the node moves to 50882. Its hidden service only
forwards 50881 to 127.0.0.1:50881, so other nodes cannot reach it.

The check now binds the same way run_tor() does (127.0.0.1, SO_REUSEADDR). Only the node's own
Socks5Client reserves a port; the clients for single connections no longer do.

Tested on Linux, loopback only (not on the Tor network): with a TIME_WAIT connection on 50881,
main picks 50882 and this branch picks 50881; while another socket still listens on 50881, this
branch picks 50882. Full build and the offline tests pass.

This change was written with AI assistance.
```
（提交说明里已带 Co-Authored-By；分支上的提交保留原标题，没改成 type(scope) 格式。要改的话：`fix(tor): keep the same port after a quick restart`。）

## 过程记录（自己做的决定）
- 备稿分支上的提交信息保持原样（保证和原稿逐字一致，也贴合上游风格）；只有本次新写的提交用 type(scope) 格式。
- 笔记分支的第二个提交一开始作者成了默认身份，已改回并对这个本次新建的分支做了一次 force-with-lease。其他分支没有改写过。
- 环境默认开着 commit 自动签名（commit.gpgsign=true），没改动；和钱包签名无关。
- 为跑测试 apt 装了依赖、mingw-w64、iproute2。

## 进度
- 已完成：取分支、合并/变基、审读、编译、测试、推分支、排序、PR 草稿
- 进行中：无
- 没做：Windows 真机、界面点击、AppImage 安装步骤复跑

## lane-nero 第 2 棒补充（08:20–08:50 UTC）
和上面的任务同时在做（开棒时它一个多小时没提交，误以为已停），编译和离线测试结论一致。排序和 PR 草稿以上面为准。下面只记多出来的部分：
- **replies 现在带测试了**：改用 `claude/ns-replies` e2fca14（= 原备稿 + close() 清 received 缓冲 + tests/client_reply_test.cpp 和 CMake 目标）。备稿 6/6；同一测试 main b2cea8f 1/6（第 2 个请求拿到第 1 个的迟到回复）。
- **haveno 测试目标已补**：`claude/ns-haveno-price` 19baef4（= 原备稿 + haveno_price_test 的 CMake 目标，编过，18/18）。上面"只能手工编"一条由此解决。空的 `#else #endif` 是上游 kraken.cpp 同款写法，可以不改。
- 仍要在 haveno PR 里说明：Automatic 模式下其他来源都没价时会新增一次对 haveno.markets 的请求。
- haveno 对应 #368（维护者自己开的议题），若维护者先问起价格源，可提到第一个送。

### PR 草稿补充（英文，不发）：match replies from the daemon to their requests
> The GUI's client takes whatever arrives next as the answer to its current request. If one request times out and its reply shows up later, the next request gets that reply.
>
> Each request now has a transaction id, late replies are skipped, and a reply is read until the whole message has arrived. Errors carry the id in `error.data`, since `Error` has no tid field. A reply without an id is still accepted, so an older daemon keeps working.
>
> tests/client_reply_test.cpp runs the real Client against a fake daemon: 6/6 with this change, 1/6 on main. neroshopd and the GUI build on Ubuntu 24.04. I did not run the GUI against a live daemon.
>
> I wrote this with AI assistance (Claude).
