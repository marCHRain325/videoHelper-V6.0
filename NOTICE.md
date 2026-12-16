# 来源与修改说明（NOTICE）

## 1. 原始项目

本项目（V6.0）是基于以下公开项目的**第三方修改版**：

- 原始项目：<https://github.com/heyblackC/yuketangHelper>
- 原始文件：`videoHelper_v5.py`
- 原始文件固定链接：<https://github.com/heyblackC/yuketangHelper/blob/426dd28ada490a9648f2ba9eb0b907081cb1183e/videoHelper_v5.py>
- 原始提交：`426dd28ada490a9648f2ba9eb0b907081cb1183e`
- 原始提交说明：`新增 videoHelper_v5：适配 2026 年雨课堂新版心跳校验`
- 原始提交作者：Zhihao_Bai（2026-12-11）
- 原始项目仓库作者/维护者：heyblackC
- 原始 `videoHelper_v5.py` 文件头注明的早期作者：zk chen（`videoHelper v4`）

## 2. 本版本（V6.0）的主要修改

- 移除个人 cookie、sessionid、学校代码等配置，不把登录凭据写入代码。
- 默认使用微信扫码登录；本地保存的 `cookies.json` 失效时自动重新弹出二维码。
- 适配 `www.yuketang.cn` 的新课程列表接口 `/v2/api/web/courses/list?identity=2`。
- `user_id / course_id / sku_id / ccid` 改为从 `leaf_info` 获取。
- 请求头使用 `xtbz: ykt`，并补充 `uv-id`、`university-id`、`classroom-id`。
- 章节列表递归解析，并使用学习日志的 `pub_news` 目录做补充去重。
- 发送心跳后轮询进度，用进度接口校正视频时长，直到完成。
- 新增命令行参数 `--test`、`--course`、`--all`、`--dry-run`、`--limit`、`--video`、`--qr-login`。
- 新增本地 mock 全流程测试 `test_video_helper.py`。

## 3. 版权与许可说明

原始项目在提交 `426dd28ada490a9648f2ba9eb0b907081cb1183e` 下**没有提供 LICENSE 文件**。

- 原始代码的版权归原作者及相关权利人所有。
- 本仓库不声称拥有原始代码的版权，也不以任何方式替代原作者的授权。
- 本仓库只是对原始代码进行修改后的非官方版本；如原作者或权利人另有许可要求，请以原作者的要求为准。

## 4. 非官方声明

本项目不是 `heyblackC/yuketangHelper` 的官方版本，与原作者不存在隶属、合作或背书关系。

如原始项目作者对来源标注或仓库发布有异议，可通过本仓库的 GitHub Issue 联系维护者。
