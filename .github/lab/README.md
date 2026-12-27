# 在 GitHub Actions 的 Linux 虚机验证两版 neroshopd

本机跑过内存替身和离线脚本检查。尚未在 Linux 编译、创建命名空间或启动真实守护进程。实验保留真实 DHT 和数据库，代理只在回环上转发字节。它能检查读写命中率，不能估算 Tor 延迟。

## 准备

用非 root 的 Ubuntu runner，需可执行 `sudo -n unshare --net --pid`，并有 `ip`、`setpriv`、`sha256sum`、Python 3.9+、CMake、C++17 编译器、protoc 及匹配的 Protobuf 库。构建机须先按仓库 README 准备 Linux 系统依赖、递归子模块及 Monero 静态库。脚本不下载任何东西，不启动 Monero、I2P 或 Tor。

从包含 `repo/`、`out.bundle` 和 `lab/` 的目录执行。若检出已有 `net/lookup`，直接使用即可。否则在已有主线及依赖的 checkout 中取出分支，并确保历史包含 `4db5a3a2`。

```sh
git -C repo fetch ../out.bundle refs/heads/net/lookup:refs/heads/net/lookup
git -C repo rev-parse 4db5a3a2 net/lookup
```

`repo/external/monero-cpp/external/monero-project/build/release/lib/libwallet.a` 和配套 Monero 库应已就位。若尚未生成 `repo/build/{libmonero-cpp.a,libsqlite3.a,libfmt.a}`，在已有这些依赖源码的机器上执行

```sh
nice -n 15 cmake -S repo/external -B repo/external
nice -n 15 cmake --build repo/external --parallel 2 --target monero-cpp sqlite3 fmt
```

## 运行

构建目录和结果目录都要用新路径。GitHub Actions 的步骤可以写成

```yaml
- name: Compare the daemons on loopback
  timeout-minutes: 90
  shell: bash
  run: |
    set -euo pipefail
    nice -n 15 python3 -B lab/selftest.py
    nice -n 15 python3 -B lab/test_relay.py
    bash lab/build.sh repo "$RUNNER_TEMP/lab-build" net/lookup
    bash lab/run.sh "$RUNNER_TEMP/lab-build" "$RUNNER_TEMP/lab-results" --nodes 80 --keys 300 --seed 417
    cat "$RUNNER_TEMP/lab-results/summary.json"
```

`build.sh` 从两个提交分别导出临时源码，共用已准备好的 external 和三个静态库。各自用自己的 proto 生成 C++ 文件，构建 Release、系统套接字和 Protobuf 版本的 `neroshopd`，记录提交和二进制校验和。默认每次并行编译 2 个文件，可设 `JOBS`。实验二进制只能通过 `run.sh` 运行。两个版本按顺序执行，每次启动 80 个普通节点及 1 个种子。普通节点可选 60 至 98 的偶数。若 runner 限制进程总数，先试 60 个。每个进程按硬件线程数开工作线程，另有管理、IPC 和网络线程。转发器要求文件描述符硬上限至少 32768。

## 隔离和启动

- `run.sh` 校验构建产物，用新的网络和 PID 命名空间，只启用 lo，降回 runner 身份。Python 在启动任何进程前核对网络命名空间已变且仅有 lo。失败即退出。PID 命名空间可在任务取消时回收子进程。
- 两版套用同一份 `prepare.py` 配置。Linux 无 Qt 时原程序按系统用户名拼配置路径，此处改读各自的 HOME。原程序 IPC 端口固定，P2P 只试 8 个端口，实验单独指定监听地址及端口。普通节点和种子均有自己的 127.2.x.y、数据目录、P2P 端口和 SOCKS 端口。两版分用两个回环子网以避免端口复用。
- 源码 `src/daemon/main.cpp` 没有可用的种子覆盖参数。临时配置把 `src/neroshop_config.hpp` 的唯一 Tor 种子替换为本地编号 0 的假域名和端口 22000。这个进程先启动，按 `is_hardcoded()` 跳过 IPC 和入网，普通节点按原有 `join_until_connected()` 逻辑入网。
- 每次先写 `$HOME/.config/neroshop/tor/hidden_service_1/hostname`，启动本地 SOCKS5 替身，执行 `neroshopd --network=tor --socks-port=N`。`TorManager::start_tor()` 探测到代理时读该文件。临时构建删除探测失败时启动真 Tor 的分支，改成直接报错。代理只按已登记的假域名和准确端口对查表，未登记的请求导致实验失败，不做域名解析，不连接外部节点。
- `wire.py` 按 `proto/message.proto`、`src/core/protocol/transport/client.hpp` 读写 Protobuf IPC。每台普通节点全程保留连接，避免最后一位客户端离开两秒后触发重发和退出。两次检查 `get key=status` 间隔 5 秒，每次核对域名、DHT 端口及至少三个邻居。所有写入完成后再给正常公告线程 5 秒。未要求路由表或公告完全收敛。参数 `--settle S` 控制入网检查后和写入结束后各等待的秒数，默认 5。设为 0 会跳过第二次入网检查，写完就读。

## 结果口径

- 两版按同一随机种子分配写者、读者及停机名单。每个键写入一个含 `metadata=order` 的合成 JSON，键为原串 SHA3-256。这里测试按键存取，不涉及 GUI 创建订单、商品签名或账户。不同节点并发，同一节点每次只发一个 IPC 请求。
- 每键在线读一次，再对随机一半普通节点发 SIGKILL，保留种子，在幸存者中另选读者再读一遍。两次读者互异且都避开写者。两阶段使用所有原定键作分母，写失败也不剔除。真实入网顺序、随机洗牌、定时维护和主机负载仍会带来波动。
- 每轮 `summary.json` 记录版本、节点、停机名单、启动时邻居数、各阶段错误码和命中率。`requests.jsonl` 逐条列阶段、节点、键、耗时、错误码和是否命中。`node-*/daemon.log` 保留标准输出和错误。两版总表在输出根目录的 `summary.json`。
- `online.rate` 和 `half.rate` 只计字节完全相同的回复。三个阶段的 `rate_5s` 都用全部计划键作分母，按严格小于 5 秒计。写入用 IPC 成功码 0 统计，计数是 `put.ok_5s`。这是回环实耗，不包含真实 Tor 的等待。实验给每次 IPC 回复 130 秒以观测主线串行等待，超过后记入 `timeouts`，换连接避免迟到响应混入下个请求。`mismatch` 表示成功码但内容不同。`codes` 中 0 代表成功，9 为副本不足，10 为只写本机，11 为找不到。意外退出、身份不符或整轮没有一次成功写入会令运行失败。

离线自测见 [SELFTEST.md](SELFTEST.md)。替身固定每键四份，输出中的比例只用于检查计数，不能用于评价两版 DHT。
