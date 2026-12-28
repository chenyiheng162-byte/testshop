# beta 成品验收相关问题

以下来自 beta 的源码和打包清单核对，尚未用成品复现。本次没有修改产品。

## 设置里的 Launch 不能启动本地 Monero 节点

在 Settings → Network → Local node 选定可执行文件后点击 Launch。预期启动进程并可连接。检查到以下两处问题。

- `qml/components/SettingsDialog.qml:1579–1580` 传入六个参数，其中包含网络字符串和恢复高度。`src/gui/wallet_manager.hpp:81` 和 `wallet_manager.cpp:507–514` 的接口只有五个参数，第五个是整数高度。
- `src/core/wallet/wallet.cpp:767–797` 的 `daemon_open` 启动逻辑整段在注释中。即使参数调用成功，也没有对应的启动操作。两种包的构建清单也都没有 `monerod`。

验收影响是必须单独准备隔离守护进程，直接走 Local node 的连接路径。不能把安装包首启成功当成可启动私链。

## 一次查找超时可能使后续发现等待接近五分钟

两个节点之间丢一次查询，马上恢复转发，再查一个未缓存键。`src/core/protocol/p2p/node.cpp:1796–1841` 遇到超时会增加失败计数，后续查询只向 Active 节点发送。`3422–3429` 将首次失败计为 Inactive。`2282–2324` 的心跳成功才重置这个计数，间隔见 `src/neroshop_config.hpp:51`。其他连接事件可能缩短等待，实际持续时间要看测试。

验收中保留断网期间的真实丢帧证据，恢复段最多等 345 秒，并在结果中写入动作耗时。没有通过清库或手动恢复路由来缩短它。
