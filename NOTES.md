# neroshop 备稿核查（2026-12-26 UTC 云端无人值守）

上游基线：upstream/main = b2cea8fe（任务里写的 b7f384b3 之后又合了 #373/#374）。

## 版本对应（取最新最完整的一份）
| 旧备稿 | 采用 | 理由 |
|---|---|---|
| nf/s4-windows | nf/y1-b-windows | 基于 b7f384b，已解 #369 冲突（旧版在 sam_client.cpp 仍冲突） |
| nf/p2-known-peers-5 | nf/y1-b-peers | range-diff 只差署名行 |
| nf/p3-haveno-price | nf/y1-b-haveno | 同上 |
| nf/s3-appimage | nf/y1-b-readme | 去掉了 lab 脚本和 CI 文件 |
| nf/s2-index | nf/y1-b-keep / -replies / -debounce | s2-index 只是实验目录(lab-s2i)，正式改动在这三份 |
另有 nf/y1-b-keepport、nf/y1-b-reservation。

## 合并/变基结果（静态阶段）
- #370、#371、#372 单独、两两、三个一起合到 main：全部干净。
- 9 份 y1-b 变基到 main：全部干净，内容与原来逐字相同（range-diff `=`）。
- #370 × Windows：node.cpp run_tor() 断开连接处冲突。取舍：用 #370 那边（不手动 close，交给 ~Socks5Client()）。
  注意 Windows 版 ~Socks5Client()→close() 已是 close_socket()，行为保留。
- #372 × reservation：tests/CMakeLists.txt 冲突（两边都在同一处加测试，都保留即可）。

## 初步审读（详见最终版）
- haveno：haveno.cpp 末尾有空的 `#else #endif`；haveno_price_test 没加进 tests/CMakeLists（只能手工编）。
- replies：Client 新增 received 缓冲和计数器，无锁；需确认 GUI 是否多线程调用。
- #371：announce_log 只增不减，同一 key 重复 cache() 会重复发。

## 进度
- 已完成：取分支、合并/变基检查、读 diff、装依赖、编 Monero 静态库
- 进行中：编 upstream/main 对照
- 没做：编 PR 合并版、编第一备稿、测试、排序、PR 草稿
