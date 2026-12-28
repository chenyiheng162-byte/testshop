# 私有 stagenet 的边界

**只做接入预检，出块数固定为零。** 从空链开始，首笔区块奖励约需 60 个区块才会解锁。只出几个块肯定没有可花的奖励，直付和托管都不能成立。这里停下等你决定资金和环境。GitHub Actions 工作流没有挖矿步骤。

## 能接入到哪一步

- `src/core/wallet/wallet.hpp:49–51,213` 固定 stagenet 和本地 RPC 端口 38081。`wallet.cpp:798–885` 的 Qt 路径会向 `127.0.0.1` 的 `/get_info` 发送 POST，要求 HTTP 200，正文至多 64 KiB，不跟随跳转。必须同时满足 `status="OK"`、`nettype="stagenet"`、`stagenet=true`、`mainnet=false`、`testnet=false`。这里没有要求连上公共节点，也没有要求达到公共链高度。符合这些条件的私有 stagenet 有机会通过这层检查。
- 接下来仍须 SDK 的 `is_connected_to_daemon()` 返回真。支付还要看 `src/gui/wallet_session.hpp:52,178–204` 的钱包同步状态，以及 `wallet.cpp:327–368` 的最终同步和可用余额检查。空链探测无法证明钱包同步、现代交易兼容性、资金充足或多签可用。按助记词恢复时，`wallet.cpp:195` 会把零高度改为 1580000，短链应明确填 1。
- `src/core/wallet/monero/multisig_wallet.cpp:85–90` 区分正式 stagenet 与专用回归配置。原来的 `in/regtest:tests/escrow_regtest/escrow_regtest.cpp:32,77,114` 明确选择主网地址前缀并启用 regtest，无法供 beta 成品直接付款。
- `tests/escrow/real_flow_test.cpp:234–239,358–368` 和 `tests/escrow_wallet/escrow_wallet_test.cpp:121,415–422` 给出奖励成熟窗口、环签名所需输出、普通转账等待解锁的依据。旧测试首次出 130 块，给买家转账后再出 11 块，结算后还继续确认。130 是该夹具选择的数量，不能作为 stagenet 充分条件。固定难度也不会缩短锁定期或自动跳过硬分叉高度。即便以后扩大预算，也要单独核对对应版本的共识规则、检查点、可选输出数量和钱包刷新起点。
- 两个打包脚本都没带 `monerod`。`wallet.cpp:767–797` 的启动实现处于注释内。`external/monero-cpp` 在本次离线检出中只有 gitlink，无法核查其下游守护进程具体版本对非 regtest 出块 RPC 和固定难度选项的支持。没有把这些选项当成已跑通的发币方法。

## 执行和判读

默认执行 `python3 ci/cross/chain.py` 只打印 JSON，不访问任何节点。若另备可信的 Linux x86_64 守护程序，可在**全新、仅 lo 已启用的 Linux 网络命名空间内以非 root 用户**运行以下可选预检。独立网络命名空间应与 PID 1 不同，或使用具有 `/.dockerenv` 标志的 Docker 容器并明确指定 `--network none`。只要有 lo 之外的网卡就拒绝运行。程序不会搜索 PATH，也不接受 URL、链数据目录、钱包、密钥或附加参数。

```bash
timeout -k 2 45 python3 ci/cross/chain.py --monerod "$MONEROD"
```

脚本在工作目录内新建临时空数据目录和空配置，清空继承的代理环境，用 `/usr/bin/taskset` 限定一个 CPU，显式指定 `--stagenet --offline --fixed-difficulty 1`，禁用自动更新、UPnP 和 ZMQ，RPC 与 P2P 只绑定回环。先检查监听 socket 归刚启动的子进程所有。打开 `--restricted-rpc` 禁用挖矿控制接口。预检唯一使用的请求是只读 `/get_info`，额外要求离线、无上游、无对端、高度为 1。结束或失败时关停子进程并清理临时数据。缺少字段、版本不接受启动参数、守护程序不响应等都按预检失败记录，不能由此断言 beta 存在缺陷。

顶层 `status=not_run` 指发币步骤。独立字段 `probe.status` 只指 RPC 预检，未提供守护程序为 `not_run`，实测通过为 `pass`，探测失败为 `fail` 且进程返回 1。退出码 0 不能证明发币成功。本机没有实际启动守护程序。纯逻辑测试用假响应和模拟子进程验证边界，既不发 RPC 也不启动成品。

在隔离环境中可用 `with chain.genesis(binary) as rpc_url:` 保持同一个隔离守护程序存活，供成品在窗口中尝试连接本机 stagenet。作用域开始和正常结束时都核对创世高度和连接数，异常时也停止进程。工作流只在跨端场景的 Linux 端查找发行版提供的 `monerod`。Windows 或 Wine 端在自己的回环端口运行 `rpc.py`，用同一 job 的私有目录递送白名单中的只读请求。Linux 端只向本次启动的固定回环端口查询，响应原样传递，拒绝重定向、未知方法和超限数据。客户端第一次实际同步能否通过还取决于 RPC 版本、方法覆盖和创世链状态。没有用模拟余额、修改网络字段或预填订单来补足这一步。未付款订单不能算到账、放款或退款。
