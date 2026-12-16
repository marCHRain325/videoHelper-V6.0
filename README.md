# videoHelper V6.0（雨课堂刷课助手）

雨课堂视频自动学习助手（非官方修改版，扫码登录）。

> **来源特别说明（重要）**
>
> 本项目是第三方修改版，**不是** `heyblackC/yuketangHelper` 的官方版本，也不代表原作者的观点或背书。
>
> - 原始项目：<https://github.com/heyblackC/yuketangHelper>
> - 原始文件：`videoHelper_v5.py`，commit `426dd28ada490a9648f2ba9eb0b907081cb1183e`
>   <https://github.com/heyblackC/yuketangHelper/blob/426dd28ada490a9648f2ba9eb0b907081cb1183e/videoHelper_v5.py>
> - 原始提交说明：`新增 videoHelper_v5：适配 2026 年雨课堂新版心跳校验`（提交作者 Zhihao_Bai，2026-12-11）
> - 原始 `videoHelper_v5.py` 文件头注明：基于 **zk chen** 的 `videoHelper v4` 修改。因此也感谢 zk chen 的早期工作。
> - 原始项目在该提交下**没有 LICENSE 文件**；原始代码版权归原作者所有。本仓库仅是在原始代码基础上的非官方修改版。
>
> **V6.0 相对原始 V5 的主要修改**：移除个人 cookie、学校代码等配置；默认改为微信扫码登录，登录失效时自动触发扫码；适配 `www.yuketang.cn` 的新课程列表接口、`leaf_info` 字段和 `xtbz: ykt` 请求头；章节列表递归解析并用学习日志 `pub_news` 补充；心跳后轮询进度校正时长；新增 CLI 选项和本地 mock 测试。完整说明见 [NOTICE.md](NOTICE.md)。

默认使用**微信扫码登录**，代码中不保存任何账号、cookie 或学校代码。

## 功能

- 拉取当前账号课程列表（`/v2/api/web/courses/list?identity=2`）
- 递归解析章节视频，并用学习日志的 `pub_news` 目录做补充去重
- 发送观看心跳并轮询进度，直到视频完成
- 单个视频/单个课程出错不会中断后面的视频
- 登录失效时自动弹出二维码；扫码成功后把 cookies 保存到本地 `cookies.json`
- 支持 `--test`、`--course N`、`--all`、`--dry-run`、`--limit`、`--video ID`

## 环境

- Python 3.8+
- 依赖：`requests`、`websockets`、`Pillow`

```powershell
pip install -r requirements.txt
```

## 使用

```powershell
# 交互模式：列出课程后选择，登录失效会自动弹出二维码
python videoHelper.py

# 只试第一个未完成的视频
python videoHelper.py --test

# 指定课程（编号对应课程列表中的编号）处理
python videoHelper.py --course 3

# 处理所有课程
python videoHelper.py --all

# 只列出课程和视频，不发心跳
python videoHelper.py --dry-run

# 主动重新扫码登录
python videoHelper.py --qr-login
```

首次运行或 `cookies.json` 失效时会自动开始扫码登录，二维码约 60 秒有效，过期会自动刷新。

## 文件

| 文件 | 说明 |
| --- | --- |
| `videoHelper.py` | 主脚本 |
| `test_video_helper.py` | 本地 mock 全流程测试，不访问真实站点 |
| `requirements.txt` | 依赖 |
| `VERSION` | 版本号 |
| `cookies.json` | 运行时生成的登录状态，已加入 `.gitignore` |
| `login_qr*.png/jpg` | 运行时生成的二维码，已加入 `.gitignore` |

## 来源与致谢

- 原始项目：[heyblackC/yuketangHelper](https://github.com/heyblackC/yuketangHelper)
- 原始 V5 文件：[videoHelper_v5.py @ 426dd28](https://github.com/heyblackC/yuketangHelper/blob/426dd28ada490a9648f2ba9eb0b907081cb1183e/videoHelper_v5.py)
- 原始 V5 提交作者：Zhihao_Bai（2026-12-11）
- V5 文件头注明的 V4 作者：zk chen
- 原始项目仓库作者/维护者：heyblackC
- 原始项目在该提交下未附 LICENSE 文件；本仓库的修改部分仅作学习与交流使用，原始代码版权归原作者所有。

## 测试

```powershell
python -m unittest -v test_video_helper
```
