# 离线自测

在交付目录执行以下命令。独立复验中，Python 3.9.6 与 3.13.18 分别通过 7、6、8 项，共各 21 项。沙箱拒绝了 `nice` 的降优先级请求，命令仍执行完毕。

```sh
nice -n 15 python3 -B lab/selftest.py
nice -n 15 python3 -B lab/test_relay.py
nice -n 15 python3 -B lab/test_followup.py
nice -n 15 bash -n lab/build.sh
nice -n 15 bash -n lab/run.sh
```

- `selftest.py` 用进程、TCP 和等待的内存替身执行实际驱动与 IPC 编解码。检查启动、目录、端口、两轮计划、停机名单、日志和计数。含中途失败清理、错误值、缺键、错事务号、分段消息、超时重连、严格小于 5 秒。
- `test_relay.py` 检查隔离条件、代理握手、双向转发、未知地址和离线端口、IPC 超时换连接。未监听任何 TCP 端口。
- `test_followup.py` 检查入网后等待、同一目录重启、预登记种子旧联系人、相同掉线名单、抽样本地快照、P50/P95 含失败、IPC 成功和部分失败、后台及退出观察、订单字段。替身固定每键四份，按预设在重启后仅留作者或恢复四份。输出比例仅检查脚本计数。
- 在临时源码副本上执行过 `prepare.py` 的替换检查。本机没有执行 Linux 命名空间、CMake、真实 Protobuf 编译或守护进程。云验见 [README.md](README.md)。

## 检查订单数据

m4 的合成订单用空 `items`，逐笔喂给移植的 C++ 回放筛选器后，0/300 触发发布。新版改用含一条非空 `seller_id` 的记录，通过 300/300。这里用内存缓存和计数回调，只检查输入能否触发回放。下面是用已检出 `net/republish` 的源码复跑的命令。

```sh
nice -n 15 clang++ -std=c++17 -Irepo/src/core/protocol/p2p \
  -isystem repo/external/json/single_include lab/check_records.cpp -o check_records
nice -n 15 python3 -B -c 'import sys; sys.path.insert(0, "lab"); import bench
for row in bench.plan(80, 300, 417)[1]:
    print(*row[:2])' > records.txt
nice -n 15 ./check_records < records.txt
```
