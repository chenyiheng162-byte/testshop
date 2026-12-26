# neroshop 备稿核查（2026-12-26 UTC 云端无人值守）

上游基线：upstream/main = b2cea8fe（任务里写的 b7f384b3 之后又合了 #373/#374）。

## 版本对应（取最新最完整的一份）
| 旧备稿 | 采用 | 理由 |
|---|---|---|
| nf/s4-windows | nf/y1-b-windows | 基于 b7f384b，已解 #369 冲突 |
| nf/p2-known-peers-5 | nf/y1-b-peers | 同内容，基于新 main |
| nf/p3-haveno-price | nf/y1-b-haveno | 同内容，基于新 main |
| nf/s3-appimage | nf/y1-b-readme | 去掉了 lab 脚本和 CI 文件 |
| nf/s2-index | nf/y1-b-keep / -replies / -debounce | s2-index 只是实验目录(lab-s2i)，正式改动在这三份 |
另有 nf/y1-b-keepport、nf/y1-b-reservation。

## 结果表
（待填）

## 进度
- 已完成：取上游和所有分支、建笔记
- 进行中：合并/变基检查、代码审读
- 没做：编译、测试、排序、PR 草稿
