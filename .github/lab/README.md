# 在 Linux 虚机比较 neroshopd

本机只运行了内存替身测试和临时源码配置检查。云上需编译并启动真实守护进程。实验在隔离的回环网络上使用真实 DHT、SQLite、Protobuf 和系统套接字。延迟不能外推到真实 Tor。

## 准备

用非 root 的 Ubuntu runner，需要可执行 `sudo -n unshare --net --pid`，并有 `ip`、`setpriv`、`sha256sum`、Python 3.9+、CMake、C++17 编译器、protoc 及匹配的 Protobuf 库。先按仓库 README 备齐 Linux 依赖、递归子模块及 Monero 静态库。脚本不下载依赖，不启动 Monero、I2P 或 Tor。

从有 `repo/`、`out.bundle` 和 `lab/` 的目录执行。若已有两个本地分支，跳过 fetch。若已检出其中一个分支，只取缺少的分支，或在主线检出中取两支。

```sh
git -C repo fetch ../out.bundle refs/heads/net/lookup-2:refs/heads/net/lookup-2 \
  refs/heads/net/republish:refs/heads/net/republish
git -C repo rev-parse 4db5a3a2 net/lookup-2 net/republish
```

`repo/external/monero-cpp/external/monero-project/build/release/lib/libwallet.a` 和配套库应已就位。若还没有 `repo/build/{libmonero-cpp.a,libsqlite3.a,libfmt.a}`，在已备好依赖源码的机器上执行

```sh
nice -n 15 cmake -S repo/external -B repo/external
nice -n 15 cmake --build repo/external --parallel 2 --target monero-cpp sqlite3 fmt
```

## 运行

各输出目录都用新路径。下面的命令适用于 GitHub Actions 的 bash 步骤。

```sh
set -euo pipefail
nice -n 15 python3 -B lab/selftest.py
nice -n 15 python3 -B lab/test_relay.py
nice -n 15 python3 -B lab/test_followup.py
bash lab/build.sh repo "$RUNNER_TEMP/lab-build" net/lookup-2 net/republish
bash lab/run.sh "$RUNNER_TEMP/lab-build" "$RUNNER_TEMP/lab-probe" --nodes 80 --probe
bash lab/run.sh "$RUNNER_TEMP/lab-build" "$RUNNER_TEMP/lab-results" \
  --nodes 80 --keys 300 --seed 417 --restart 300
cat "$RUNNER_TEMP"/lab-{probe,results}/summary.json
```

原两版入口仍可用。省去 build.sh 的最后一个参数即只比较主线和查找分支。省去 `--restart 300` 即只做写入、在线读和掉半读。

`build.sh` 按提交导出临时源码，共用已备好的 external 和三个静态库。分别用对应的 proto 生成 C++ 文件，构建 Release 版 `neroshopd`，记录提交和二进制校验和。默认并行编译 2 个文件，可设 `JOBS`。仅通过 `run.sh` 运行。各版顺序执行，每次启动 80 个普通节点及 1 个种子。普通节点可选 60 至 98 的偶数。每进程按硬件线程数开工作线程，另有 IPC、管理、网络等线程。请预留进程、线程及磁盘空间，转发器的文件描述符硬上限需至少 32768。

## 先单测后台和退出路径

`--probe` 单独起网。临时源码中的 `prepare.py` 配置仅让三个指定合成键的远端 FIND_NODE 应答端等待 1.5 秒。公告或退出重发查找这些键时也会等待，占用对端工作线程。三个键选自顺序入网的小实验图，使第一批联系人和全局最近三台尽量不同。正常批量工作负载使用另一组键。

- `background` 从 1 号写入。等待 IPC 回复最多 5 秒，要求成功码 0 且总耗时严格小于 5 秒。收到后立即关掉原连接并重连。向各普通节点发 `get` 加 `local=1`，只读本机 RAM 和 SQLite，记录当时以及再过 32 秒的持有者。初次快照必须至少有三台远端，第二次必须包含初次持有者。两次快照都在回复之后，不能直接用于数回复前已收到的确认。
- 查看 `background.added` 和 `later`，对照 `global_nearest`。后者按普通节点主机名的 SHA3-256 算完整 XOR 距离，排除作者。80 台时参考前三为 50、75、59。并发入网可改变可达集合。若两次快照相同，只说明窗口里没观测到新增副本，应换规模再试。
- 2 号和 3 号另写两个键，采用同样的五秒标准。取一次 3 号键的本地快照，随后对 2 号发 SIGINT，对 3 号只关闭最后一个 IPC 客户端。两者均须在 45 秒内以 0 退出，记 `shutdown.exit_s` 和 `disconnect.exit_s`。再查 3 号键的 `after_exit` 和 `added`，至少要有一份仍在线。最后一个 IPC 客户端离开会触发原有退出重发，不能把这时观测到的增量都归给原写入的后台任务。

## 批量与重启

- 每版按同一随机种子分配写者、读者和停机名单。每键是一个含 `metadata=order`、订单号和一条带 `seller_id` 的记录的合成 JSON，键为原串 SHA3-256。仅测按键读写。各节点并发，同一节点一次只发一个 IPC 请求。全程保留 IPC 连接，避免触发退出重发。
- `get key=status` 核对域名、端口及至少三个邻居。参数 `--settle S` 控制首次核对后和批量写入后各等待的秒数，默认 5 秒。若大于零，在写前再核对一遍。未要求路由、后台和公告完全收敛。
- 每键在线读一次。再向随机一半普通节点发 SIGKILL，保留种子，在幸存者中另选读者再读一次。两位读者不同且避开写者。
- `--restart S` 在上述读完后强停余下的普通节点及种子。全体用原 HOME 和主机名重启，种子可从 SQLite 读取旧联系人，转发器提前登记已知路由。再次核对邻居后等待 S 秒，抽查前五个键的本地持有者，记 `restart_sample`。随后停掉同一半节点，用相同的幸存读者读同一组键，记 `restart_half`。邻居达到三个不保证入网重试已结束。等待 300 秒也不保证所有缓存都已回放，尤其是大缓存或连接较慢时。比较不同等待时间及 `restart.log`，区分窗口内尚未恢复与读者找不到。
- 各阶段按全部计划键作分母，写失败也计入。读命中须与原值完全相同。按严格小于 5 秒统计 `rate_5s`，写入用 IPC 成功码 0 统计，计数为 `put.ok_5s`。批量阶段等待 IPC 回复最多 130 秒以观察慢请求，超时后换连接。P50 和 P95 对全部耗时排序取向上取整的序位，含失败和超时。此处测的是回环 IPC 耗时，未运行 GUI 或模拟真实 Tor。
- 每版 `summary.json` 记录版本、节点、名单、邻居数、各阶段错误码和命中率。`requests.jsonl` 逐条列阶段、节点、键、耗时、错误码和是否命中。`codes` 中 0 代表成功，9 为副本不足，10 为只写本机，11 为找不到。`mismatch` 表示成功码但内容不同。各节点标准输出和错误在 `node-*/daemon.log`、`node-*/restart.log`。总表在输出根目录的 `summary.json`。

## 隔离

`run.sh` 校验二进制，在新的网络和 PID 命名空间里只启用 lo 并降回 runner 身份。Python 在启动任何进程前复核网络命名空间已变且仅有 lo，否则退出。PID 命名空间可在取消时回收子进程。

`prepare.py` 只修改构建目录下的临时源码。用各自的 HOME 替换按系统用户名拼出的路径，指定独立的回环地址、IPC、P2P 和 SOCKS 端口。编号 0 的本地假域名和端口 22000 替换唯一 Tor 种子。按源码的 `is_hardcoded()` 跳过种子 IPC，普通节点沿用 `join_until_connected()`。先写各自的 `$HOME/.config/neroshop/tor/hidden_service_1/hostname` 并启动 SOCKS5 替身，再执行 `neroshopd --network=tor --socks-port=N`。临时构建删掉探测失败时启动真 Tor 的路径。转发器只按已登记的假域名及端口对查表，未登记请求使实验失败，不解析外部域名。

离线自测见 [SELFTEST.md](SELFTEST.md)。
