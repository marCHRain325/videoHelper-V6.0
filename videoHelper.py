# -*- coding: utf-8 -*-
# 雨课堂视频自动学习脚本 V6.0
# 本项目是第三方修改版（非官方版本），原始来源：
#   原始项目：https://github.com/heyblackC/yuketangHelper
#   原始文件：videoHelper_v5.py @ commit 426dd28ada490a9648f2ba9eb0b907081cb1183e
#   https://github.com/heyblackC/yuketangHelper/blob/426dd28ada490a9648f2ba9eb0b907081cb1183e/videoHelper_v5.py
#   原始 V5 文件头注明基于 zk chen 的 videoHelper v4 修改；感谢 heyblackC、zk chen 及原始提交作者 Zhihao_Bai。
#   V6.0 的主要修改见 README.md / NOTICE.md（扫码登录、移除个人配置、新接口适配等）。
# 登录方式：微信扫码登录；cookies 只保存在本地 cookies.json（已加入 .gitignore），不写入代码
# 适配 2026-12 的 www.yuketang.cn 页面，请求头 xtbz: ykt
#   - 课程列表改用 /v2/api/web/courses/list?identity=2（旧 user-courses 接口已返回空）
#   - 不再依赖 /edu_admin/check_user_session/（该接口在 www 上对云课堂用户返回“未绑定”）
#   - user_id / course_id / sku_id / ccid / 时长从 leaf_info 里取
#   - 章节列表递归解析，并可从学习日志的 pub_news 兜底补齐
#   - 心跳格式沿用 v5；边发心跳边查进度，直到刷满为止
#   - 单个视频/单个课程出错不影响后面的视频
import argparse
import json
import os
import random
import re
import string
import sys
import time
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ===== 登录信息：不在代码里保存；运行时自动从 cookies.json 读取或扫码登录 =====
csrftoken = ""
sessionid = ""
BASE = "https://www.yuketang.cn"
UV_ID = "0"                          # 0 表示不使用默认学校代码，实际使用课程列表/leaf_info 返回的 university_id

# ===== 可调参数 =====
VIDEO_LEAF_TYPE = 0
STEP = 5.0            # 每个心跳前进的秒数
BEATS_PER_POST = 50   # 每个请求打包的心跳数
MAX_VIDEO_SECONDS = 4 * 3600
TIMEOUT = (15, 40)
COOKIE_FILE = "cookies.json"

session = requests.Session()
_retry = Retry(total=6, connect=6, read=4, backoff_factor=2,
               status_forcelist=[429, 500, 502, 503, 504], allowed_methods=None)
session.mount("https://", HTTPAdapter(max_retries=_retry))
session.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Content-Type': 'application/json',
    'Accept': 'application/json, text/plain, */*',
    'xtbz': 'ykt',
})


def init_auth():
    """把当前已加载的登录信息放进 requests 的 cookie jar。"""
    host = urlparse(BASE).hostname or "www.yuketang.cn"
    session.cookies.clear()
    for name, value in (
        ("csrftoken", csrftoken),
        ("sessionid", sessionid),
        ("university_id", str(UV_ID)),
        ("platform_id", "3"),
    ):
        if value:
            session.cookies.set(name, value, domain=host, path="/")


def current_csrf():
    return session.cookies.get("csrftoken") or csrftoken


def api_headers(uv_id=None, classroom_id=None, xtbz="ykt", extra=None):
    uv = str(uv_id or UV_ID)
    h = {
        "x-csrftoken": current_csrf(),
        "university-id": uv,
        "uv-id": uv,
        "xtbz": xtbz,
        "Referer": BASE + "/v2/web/index",
    }
    if classroom_id is not None:
        h["classroom-id"] = str(classroom_id)
    if extra:
        h.update(extra)
    return h


def get(url, **kw):
    kw.setdefault("timeout", TIMEOUT)
    return session.get(url, **kw)


def post(url, **kw):
    kw.setdefault("timeout", TIMEOUT)
    return session.post(url, **kw)


def parse_json(resp, what):
    if resp.status_code >= 400:
        raise RuntimeError("%s失败：HTTP %s %s" % (what, resp.status_code, resp.text[:200]))
    try:
        return resp.json()
    except Exception:
        raise RuntimeError("%s返回非 JSON：HTTP %s %s" % (what, resp.status_code, resp.text[:200]))


def find_key(obj, key):
    """在嵌套的 json 里找第一个名为 key 的非空字段"""
    if isinstance(obj, dict):
        if key in obj and obj[key] not in (None, ""):
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


# ---------------------------------------------------------------------------
# 登录 / 账号
# ---------------------------------------------------------------------------
def get_courses():
    """新接口：GET /v2/api/web/courses/list?identity=2"""
    r = get("%s/v2/api/web/courses/list" % BASE, params={"identity": 2},
            headers=api_headers())
    j = parse_json(r, "获取课程列表")
    if j.get("errcode") not in (0, "0", None) or j.get("success") is False:
        raise RuntimeError("获取课程列表失败：%s" % (j.get("msg") or j.get("errmsg") or j))
    data = j.get("data") or {}
    lst = data.get("list") or data.get("product_list") or []
    courses = []
    for c in lst:
        if not isinstance(c, dict):
            continue
        course = c.get("course") if isinstance(c.get("course"), dict) else {}
        classroom_id = (c.get("classroom_id") or c.get("classroomId")
                        or c.get("id") or course.get("classroom_id"))
        name = (c.get("name") or c.get("course_name")
                or course.get("name") or course.get("course_name") or str(classroom_id))
        uv_id = (course.get("university_id") or c.get("university_id")
                 or c.get("uv_id") or UV_ID)
        sign = c.get("course_sign") or course.get("course_sign") or c.get("sign") or ""
        if classroom_id is None:
            continue
        courses.append({
            "course_name": name,
            "classroom_id": str(classroom_id),
            "university_id": str(uv_id),
            "course_sign": sign,
            "raw": c,
        })
    return courses


def get_current_user_id():
    """用于 leaf_info 里没带 user_id 时兜底。"""
    try:
        r = get("%s/v2/api/web/userinfo" % BASE, headers=api_headers())
        j = parse_json(r, "userinfo")
        data = j.get("data")
        if isinstance(data, list) and data:
            return data[0].get("user_id") or data[0].get("id")
        if isinstance(data, dict):
            return data.get("user_id") or data.get("id")
    except Exception:
        pass
    try:
        r = get("%s/api/v3/user/basic-info" % BASE, headers=api_headers())
        j = parse_json(r, "basic-info")
        data = j.get("data") or {}
        if isinstance(data, dict):
            return data.get("id")
    except Exception:
        pass
    return None


def load_cookie_file(path):
    """从 cookies.json 读取 cookie（save_cookie_file 生成的格式）。"""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    host = urlparse(BASE).hostname or "www.yuketang.cn"
    session.cookies.clear()
    for name, value in data.items():
        if isinstance(value, str) and value:
            session.cookies.set(name, value, domain=host, path="/")
    if data.get("csrftoken"):
        globals()["csrftoken"] = data["csrftoken"]
    if data.get("sessionid"):
        globals()["sessionid"] = data["sessionid"]
    if data.get("university_id"):
        globals()["UV_ID"] = str(data["university_id"])


def save_cookie_file(path=COOKIE_FILE):
    data = {}
    for name in ("csrftoken", "sessionid", "university_id", "platform_id"):
        v = session.cookies.get(name)
        if v:
            data[name] = v
    if not data:
        for c in session.cookies:
            data[c.name] = c.value
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("已保存 cookies 到 %s" % path)


def normalize_session_cookies():
    """扫码登录后，把服务端给的 cookie 统一挂到当前站点，避免新旧 sessionid 同时发送。"""
    host = urlparse(BASE).hostname or "www.yuketang.cn"
    values = {}
    for name in ("csrftoken", "sessionid", "university_id", "platform_id"):
        v = session.cookies.get(name)
        if v:
            values[name] = v
    # 如果服务端只给了本次登录的新 sessionid，用它覆盖旧值
    for name in ("csrftoken", "sessionid"):
        if values.get(name):
            globals()[name] = values[name]
    if values.get("university_id"):
        globals()["UV_ID"] = str(values["university_id"])
    session.cookies.clear()
    for name, value in values.items():
        session.cookies.set(name, value, domain=host, path="/")


def qr_login(timeout=300):
    """雨课堂微信扫码登录。成功后 cookie 会写入 session 并保存到 cookies.json。
    需要：pip install websockets
    """
    try:
        import asyncio
        import websockets
    except ImportError:
        print("扫码登录需要 websockets 库，请先执行：pip install websockets")
        return False

    session.cookies.clear()

    try:
        proxy = requests.utils.getproxies().get("https")
    except Exception:
        proxy = None

    async def flow():
        uri = "wss://www.yuketang.cn/wsapp"
        ua = ('Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) '
              'AppleWebKit/537.36 (KHTML, like Gecko) '
              'Chrome/94.0.4606.71 Mobile Safari/537.36')
        payload = {"op": "requestlogin", "role": "web", "version": 1.4,
                   "type": "qrcode", "from": "web"}
        deadline = time.time() + timeout
        qr_index = 0
        while time.time() < deadline:
            kwargs = {"open_timeout": 15, "ping_interval": 20}
            try:
                import inspect
                sig = inspect.signature(websockets.connect)
                if "additional_headers" in sig.parameters:
                    kwargs["additional_headers"] = {"User-Agent": ua}
                    kwargs["origin"] = "https://www.yuketang.cn"
                else:
                    kwargs["extra_headers"] = {"User-Agent": ua,
                                               "Origin": "https://www.yuketang.cn"}
                if "proxy" in sig.parameters and proxy:
                    kwargs["proxy"] = proxy
            except Exception:
                pass
            try:
                async with websockets.connect(uri, **kwargs) as ws:
                    await ws.send(json.dumps(payload))
                    while time.time() < deadline:
                        raw = await asyncio.wait_for(ws.recv(), timeout=70)
                        text = raw.decode("utf-8", "ignore") if isinstance(raw, bytes) else str(raw)
                        try:
                            msg = json.loads(text)
                        except Exception:
                            msg = {}
                        ticket = msg.get("ticket")
                        if ticket:
                            qr_index += 1
                            img = requests.get(ticket, timeout=20)
                            if img.status_code == 200:
                                # 始终覆盖同一个文件名，聊天里引用的图片路径不用变
                                path = "login_qr.png"
                                try:
                                    from io import BytesIO
                                    from PIL import Image
                                    im = Image.open(BytesIO(img.content))
                                    im.save(path, "PNG")
                                except Exception:
                                    # 微信返回的通常是 JPEG，直接按魔数决定后缀，避免扩展名和内容不一致
                                    ext = "jpg"
                                    if img.content[:8] == b"\x89PNG\r\n\x1a\n":
                                        ext = "png"
                                    elif img.content[:4] == b"GIF8":
                                        ext = "gif"
                                    path = path.rsplit(".", 1)[0] + "." + ext
                                    with open(path, "wb") as f:
                                        f.write(img.content)
                                print("二维码已保存到 %s（约 %s 秒内有效），请用微信扫码"
                                      % (path, msg.get("expire_seconds", 60)), flush=True)
                                try:
                                    os.startfile(os.path.abspath(path))
                                except Exception:
                                    try:
                                        import webbrowser
                                        webbrowser.open("file://" + os.path.abspath(path))
                                    except Exception:
                                        pass
                        if "subscribe_status" in text or ("Auth" in msg and "UserID" in msg):
                            auth = msg.get("Auth")
                            user_id = msg.get("UserID")
                            if not auth or not user_id:
                                continue
                            resp = session.post(
                                "https://www.yuketang.cn/pc/web_login",
                                data=json.dumps({"UserID": user_id, "Auth": auth}),
                                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; WOW64; "
                                                       "Trident/7.0; rv:11.0) like Gecko",
                                         "Content-Type": "application/json"},
                                timeout=20)
                            if resp.status_code != 200:
                                print("扫码登录失败：HTTP %s %s" % (resp.status_code, resp.text[:200]))
                                return False
                            normalize_session_cookies()
                            print("扫码登录成功")
                            save_cookie_file()
                            return True
            except asyncio.TimeoutError:
                print("二维码过期，重新获取")
            except Exception as e:
                print("扫码登录连接异常：%s: %s" % (type(e).__name__, e))
                await asyncio.sleep(2)
        print("扫码登录超时")
        return False

    return asyncio.run(flow())


# ---------------------------------------------------------------------------
# 课程 / 视频列表
# ---------------------------------------------------------------------------
def _collect_video_leaves(node, out, seen):
    """递归从章节/小节结构里提取 leaf_type == 0 的视频。"""
    if isinstance(node, dict):
        if node.get("leaf_type") == VIDEO_LEAF_TYPE and node.get("id") not in (None, ""):
            vid = str(node["id"])
            if vid not in seen:
                seen.add(vid)
                out.append((vid, node.get("name") or vid))
            return
        for key in ("section_leaf_list", "leaf_list", "section_list"):
            children = node.get(key)
            if isinstance(children, list):
                for child in children:
                    _collect_video_leaves(child, out, seen)
    elif isinstance(node, list):
        for child in node:
            _collect_video_leaves(child, out, seen)


def get_chapter_videos(classroom_id, uv_id, course_sign=""):
    params = {"cid": str(classroom_id), "term": "latest", "uv_id": str(uv_id)}
    if course_sign:
        params["sign"] = course_sign
    r = get("%s/mooc-api/v1/lms/learn/course/chapter" % BASE, params=params,
            headers=api_headers(uv_id, classroom_id, extra={"x-client": "web"}))
    j = parse_json(r, "获取章节")
    if j.get("success") is False:
        raise RuntimeError("获取章节失败：%s" % (j.get("msg") or j.get("message") or j))
    data = j.get("data") or {}
    out, seen = [], set()
    for ch in data.get("course_chapter") or []:
        _collect_video_leaves(ch, out, seen)
    return out


def get_pub_news_videos(classroom_id, uv_id):
    """从学习日志 -> 课程课件快照里提取视频，作为章节接口的兜底/补充。"""
    r = get("%s/v2/api/web/logs/learn/%s" % (BASE, classroom_id),
            params={"actype": -1, "page": 0, "offset": 20, "sort": -1},
            headers=api_headers(uv_id, classroom_id))
    j = parse_json(r, "获取学习日志")
    if j.get("errcode") not in (0, "0", None):
        raise RuntimeError("获取学习日志失败：%s" % (j.get("msg") or j))
    activities = (j.get("data") or {}).get("activities") or []
    courseware_id = None
    for act in activities:
        if isinstance(act, dict) and act.get("courseware_id"):
            courseware_id = act["courseware_id"]
            break
    if not courseware_id:
        return []
    r = get("%s/c27/online_courseware/xty/kls/pub_news/%s/" % (BASE, courseware_id),
            headers=api_headers(uv_id, classroom_id))
    j = parse_json(r, "获取课件目录")
    data = j.get("data") or {}
    out, seen = [], set()
    for chapter in data.get("content_info") or []:
        _collect_video_leaves(chapter, out, seen)
    return out


def get_video_ids(course_name, classroom_id, uv_id, course_sign=""):
    videos, seen = [], set()
    try:
        for vid, name in get_chapter_videos(classroom_id, uv_id, course_sign):
            if vid not in seen:
                seen.add(vid)
                videos.append((vid, name))
    except Exception as e:
        print("  章节接口失败：%s" % e)
    try:
        extra = get_pub_news_videos(classroom_id, uv_id)
        added = 0
        for vid, name in extra:
            if vid not in seen:
                seen.add(vid)
                videos.append((vid, name))
                added += 1
        if added:
            print("  从学习日志补充 %d 个视频" % added)
    except Exception as e:
        print("  学习日志接口失败：%s" % e)
    print("%s 共有 %d 个视频" % (course_name, len(videos)))
    return videos


# ---------------------------------------------------------------------------
# 视频信息 / 进度 / 心跳
# ---------------------------------------------------------------------------
def get_leaf_info(classroom_id, video_id, uv_id):
    url = "%s/mooc-api/v1/lms/learn/leaf_info/%s/%s/" % (BASE, classroom_id, video_id)
    r = get(url, params={"term": "latest", "uv_id": str(uv_id)},
            headers=api_headers(uv_id, classroom_id))
    j = parse_json(r, "leaf_info")
    if j.get("success") is False:
        raise RuntimeError("leaf_info 失败：%s" % (j.get("msg") or j.get("message") or j))
    data = j.get("data") or {}
    content = data.get("content_info") or {}
    media = content.get("media") or {}
    ccid = media.get("ccid") or find_key(data, "ccid")
    duration = media.get("duration")
    if duration in (None, ""):
        duration = find_key(data, "duration")
    try:
        duration = float(duration) if duration not in (None, "") else 0.0
    except (TypeError, ValueError):
        duration = 0.0
    return {
        "raw": data,
        "ccid": ccid,
        "duration": duration,
        "user_id": data.get("user_id"),
        "course_id": data.get("course_id"),
        "sku_id": data.get("sku_id"),
        "university_id": data.get("university_id") or uv_id,
        "id": data.get("id") or video_id,
        "name": data.get("name") or content.get("name") or "",
    }


def _progress_row(j, video_id):
    data = j.get("data")
    if isinstance(data, dict):
        row = data.get(str(video_id))
        if row is None:
            row = data.get(video_id)
        if isinstance(row, dict):
            return row
        if any(k in data for k in ("completed", "rate", "video_length")):
            return data
    row = j.get(str(video_id))
    return row if isinstance(row, dict) else {}


def get_progress(cid, user_id, classroom_id, video_id, uv_id):
    url = ("%s/video-log/get_video_watch_progress/?cid=%s&user_id=%s"
           "&classroom_id=%s&video_type=video&vtype=rate&video_id=%s"
           "&snapshot=1&no_loading=true"
           % (BASE, cid, user_id, classroom_id, video_id))
    try:
        r = get(url, headers=api_headers(uv_id, classroom_id))
        j = r.json()
    except Exception:
        return None
    row = _progress_row(j, video_id)
    if not row:
        return None
    try:
        rate = float(row.get("rate")) if row.get("rate") is not None else None
    except (TypeError, ValueError):
        rate = None
    try:
        length = float(row.get("video_length")) if row.get("video_length") else None
    except (TypeError, ValueError):
        length = None
    return {
        "completed": row.get("completed"),
        "rate": rate,
        "video_length": length,
        "watch_length": row.get("watch_length"),
        "last_point": row.get("last_point"),
        "raw": row,
    }


def is_done(prog):
    return prog is not None and (str(prog.get("completed")) == "1"
                                 or (prog.get("rate") is not None and prog["rate"] >= 0.999))


def make_beat(et, cp, ts, sq, ctx, duration):
    return {
        "i": 5, "et": et, "p": "web", "n": "ali-cdn.xuetangx.com", "lob": "ykt",
        "cp": round(cp, 1), "fp": 0, "tp": round(cp, 1), "sp": 1,
        "ts": str(ts), "u": int(ctx["user_id"]), "uip": "",
        "c": int(ctx["cid"]), "v": int(ctx["video_id"]), "skuid": int(ctx["skuid"]),
        "classroomid": int(ctx["classroom_id"]), "cc": ctx["ccid"],
        "d": round(duration, 1), "pg": ctx["pg"], "sq": sq, "t": "video",
        "cards_id": 0, "slide": 0, "v_url": "",
    }


def send_beats(beats, uv_id, classroom_id):
    url = "%s/video-log/heartbeat/" % BASE
    headers = api_headers(uv_id, classroom_id, xtbz="ykt")
    for _ in range(3):
        r = post(url, json={"heart_data": beats}, headers=headers)
        m = re.search(r"Expected available in\s*([\d.]+)\s*second", r.text)
        if m:
            wait = float(m.group(1)) + 0.5
            print("  被限流，等待 %.1f 秒" % wait)
            time.sleep(wait)
            continue
        if r.status_code >= 400:
            print("  心跳 HTTP %s：%s" % (r.status_code, r.text[:300]))
        elif r.text.strip() not in ("{}", ""):
            print("  心跳返回：", r.text[:300])
        return r
    return None


def one_video_watcher(video_id, video_name, course, fallback_user_id=None):
    """返回 1=本次刷完，2=原本已完成跳过，0=失败。"""
    classroom_id = str(course["classroom_id"])
    uv_id = str(course.get("university_id") or UV_ID)

    try:
        leaf = get_leaf_info(classroom_id, video_id, uv_id)
    except Exception as e:
        print("  %s 取 leaf_info 失败：%s" % (video_name, e))
        return 0
    ccid = leaf.get("ccid")
    user_id = leaf.get("user_id") or fallback_user_id or get_current_user_id()
    cid = leaf.get("course_id")
    skuid = leaf.get("sku_id")
    if ccid is None or user_id in (None, "") or cid in (None, "") or skuid in (None, ""):
        print("  %s 缺少关键字段：ccid=%s user_id=%s course_id=%s sku_id=%s"
              % (video_name, ccid, user_id, cid, skuid))
        return 0
    uv_id = str(leaf.get("university_id") or uv_id)
    duration = float(leaf.get("duration") or 0.0)

    prog = get_progress(cid, user_id, classroom_id, video_id, uv_id)
    if is_done(prog):
        print(video_name + " 已经学习完毕，跳过")
        return 2
    print(video_name + "，尚未学习，现在开始自动学习")

    if not duration and prog and prog.get("video_length"):
        duration = float(prog["video_length"])
    known = duration > 0
    if not known:
        duration = 600.0  # 先占位；拿到时长后立即校正

    ctx = {"user_id": user_id, "cid": cid, "video_id": video_id, "skuid": skuid,
           "classroom_id": classroom_id, "ccid": ccid,
           "pg": "%s_%s" % (video_id, ''.join(random.choices(
               string.ascii_lowercase + string.digits, k=5)))}

    ts = int(time.time() * 1000)
    max_ts = int((time.time() + MAX_VIDEO_SECONDS) * 1000)
    sq, cp = 1, 0.0
    first = True
    end_checks = 0
    unknown_probes = 0

    while True:
        beats = []
        if first:
            beats.append(make_beat("loadeddata", 0, ts, sq, ctx, duration)); sq += 1
            beats.append(make_beat("play", 0, ts, sq, ctx, duration)); sq += 1
            first = False
        limit = BEATS_PER_POST if known else 1
        for _ in range(limit):
            if known and cp >= duration:
                break
            cp = cp + STEP
            if known:
                cp = min(cp, duration)
            ts = min(ts + int(STEP * 1000), max_ts)
            beats.append(make_beat("heartbeat", cp, ts, sq, ctx, duration)); sq += 1
        reached_end = known and cp >= duration
        if reached_end:
            beats.append(make_beat("videoend", duration, ts, sq, ctx, duration)); sq += 1

        send_beats(beats, uv_id, classroom_id)
        time.sleep(0.6)
        prog = get_progress(cid, user_id, classroom_id, video_id, uv_id)

        if prog and prog.get("video_length") and not known:
            duration, known = float(prog["video_length"]), True
            print("  从进度接口拿到视频时长：%.0f 秒" % duration)
            cp = min(cp, duration)
        if prog and prog.get("rate") is not None:
            print("  进度：%.1f%%" % (prog["rate"] * 100))
        if is_done(prog):
            print("  %s 学习完成！" % video_name)
            return 1

        if reached_end:
            end_checks += 1
            if end_checks >= 3:
                r = (prog or {}).get("rate") or 0
                print("  已发到视频结尾，但进度停在 %.1f%%，跳过，可稍后重跑" % (r * 100))
                return 0
            time.sleep(2)
        if not known:
            unknown_probes += 1
            if unknown_probes >= 3:
                print("  拿不到视频时长，跳过这个视频")
                return 0
        if cp > MAX_VIDEO_SECONDS:
            print("  已发送超过 4 小时的心跳仍未完成，跳过")
            return 0


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def list_courses(courses):
    for i, c in enumerate(courses):
        print("编号：%d 课名：%s" % (i + 1, c["course_name"]))


def choose_interactively(courses):
    list_courses(courses)
    while True:
        try:
            n = int(input("你想刷哪门课呢？请输入编号。输入0表示全部课程都刷一遍\n"))
        except (EOFError, KeyboardInterrupt):
            raise SystemExit("\n已取消")
        if n == 0:
            return courses
        if 1 <= n <= len(courses):
            return [courses[n - 1]]
        print("请输入 0 到 %d 之间的编号" % len(courses))


def run_course(course, test_one=False, limit=0, processed=None):
    ok, failed, attempted = 0, [], 0
    videos = get_video_ids(course["course_name"], course["classroom_id"],
                           course["university_id"], course.get("course_sign", ""))
    for vid, name in videos:
        try:
            res = one_video_watcher(vid, name, course)
        except Exception as e:
            print("  %s 出错（%s），跳过：%s" % (name, type(e).__name__, e))
            res = 0
        if res:
            ok += 1
        else:
            failed.append(name)
        if res != 2:
            attempted += 1
        if processed is not None:
            processed.append((course["course_name"], name, res))
        if test_one and res != 2:
            print("试跑结束，去网页刷新看看这个视频的进度")
            return ok, failed, True
        if limit and attempted >= limit:
            return ok, failed, True
    return ok, failed, False


def main(argv=None):
    global BASE, UV_ID
    parser = argparse.ArgumentParser(description="雨课堂云课堂视频自动学习脚本")
    parser.add_argument("--test", action="store_true",
                        help="非交互：只试第一个未完成的视频")
    parser.add_argument("--dry-run", action="store_true",
                        help="只列出课程和视频，不发心跳")
    parser.add_argument("--course", type=int, default=None,
                        help="课程编号（从 1 开始）")
    parser.add_argument("--all", action="store_true", help="处理所有课程")
    parser.add_argument("--limit", type=int, default=0,
                        help="本次最多实际处理多少个未完成视频")
    parser.add_argument("--video", default=None, help="只处理指定视频 id")
    parser.add_argument("--qr-login", action="store_true",
                        help="重新扫码登录（已保存的 cookies.json 无效时也会自动触发扫码）")
    parser.add_argument("--base", default=None, help="API 站点，默认 " + BASE)
    parser.add_argument("--uv", default=None, help="兜底学校代码，默认 " + UV_ID)
    args = parser.parse_args(argv)

    if args.base:
        BASE = args.base.rstrip("/")
    if args.uv:
        UV_ID = str(args.uv)

    init_auth()
    if os.path.exists(COOKIE_FILE):
        try:
            load_cookie_file(COOKIE_FILE)
            init_auth()
        except Exception as e:
            print("读取 %s 失败：%s" % (COOKIE_FILE, e))

    if args.qr_login:
        ok = qr_login()
        if not ok:
            return 2
        # 扫码成功后继续执行业务（如果还给了 --test/--dry-run 等）
        if not (args.test or args.dry_run or args.course or args.all):
            try:
                courses = get_courses()
                print("登录账号课程数：%d" % len(courses))
            except Exception as e:
                print("登录成功，但读取课程列表失败：%s" % e)
                return 2
            return 0

    try:
        courses = get_courses()
    except Exception as first_error:
        print("登录状态无效，开始扫码登录...")
        if not qr_login():
            print("登录失败：%s" % first_error)
            return 2
        try:
            courses = get_courses()
        except Exception as e2:
            print("扫码登录成功，但读取课程列表失败：%s" % e2)
            return 2
    if not courses:
        print("当前账号没有课程")
        return 2

    if args.dry_run:
        list_courses(courses)
        for c in courses:
            print("\n===== %s =====" % c["course_name"])
            try:
                videos = get_video_ids(c["course_name"], c["classroom_id"],
                                       c["university_id"], c.get("course_sign", ""))
                for i, (vid, name) in enumerate(videos):
                    print("  %d. %s  (id=%s)" % (i + 1, name, vid))
            except Exception as e:
                print("  获取视频列表失败：%s" % e)
        return 0

    if args.course and not (1 <= args.course <= len(courses)):
        print("课程编号超出范围：%s（共 %d 门课）" % (args.course, len(courses)))
        return 2

    if args.test:
        targets = [courses[args.course - 1]] if args.course else [courses[0]]
    elif args.course:
        targets = [courses[args.course - 1]]
    elif args.all:
        targets = courses
    elif sys.stdin is not None and sys.stdin.isatty():
        targets = choose_interactively(courses)
    else:
        # 非交互环境默认按 --test 处理，避免卡在 input()
        print("当前不是交互终端，按 --test 方式试第一个未完成视频")
        targets = [courses[0]]
        args.test = True

    if args.test and not args.course:
        print("试跑模式：只处理第一个未完成的视频")

    processed = []
    ok_total, failed_total = 0, []
    for c in targets:
        try:
            videos = get_video_ids(c["course_name"], c["classroom_id"],
                                   c["university_id"], c.get("course_sign", ""))
        except Exception as e:
            print("获取 %s 的视频列表失败：%s" % (c["course_name"], e))
            continue
        if args.video:
            videos = [(vid, name) for vid, name in videos if str(vid) == str(args.video)]

        if args.test:
            # 跳过已完成视频，找到第一个未完成后只处理它
            found = False
            for vid, name in videos:
                try:
                    res = one_video_watcher(vid, name, c)
                except Exception as e:
                    print("  %s 出错（%s），跳过：%s" % (name, type(e).__name__, e))
                    res = 0
                if res == 2:
                    continue
                found = True
                if res == 1:
                    ok_total += 1
                    print("试跑成功：%s 已学习完成" % name)
                    print("试跑结束，去网页刷新看看这个视频的进度")
                    return 0
                failed_total.append(name)
                print("试跑失败：%s" % name)
                print("试跑结束，可稍后重新运行（已完成的会自动跳过）")
                return 1
            if not found:
                print("该课程所有视频都已完成")
                continue
        else:
            for vid, name in videos:
                if args.limit and len(processed) >= args.limit:
                    break
                try:
                    res = one_video_watcher(vid, name, c)
                except Exception as e:
                    print("  %s 出错（%s），跳过：%s" % (name, type(e).__name__, e))
                    res = 0
                if res:
                    ok_total += 1
                else:
                    failed_total.append(name)
                processed.append((c["course_name"], name, res))

    print("\n全部结束：完成 %d 个，未完成 %d 个" % (ok_total, len(failed_total)))
    for name in failed_total:
        print("  未完成：", name)
    if failed_total:
        print("未完成的直接重新运行脚本即可，已完成的会自动跳过")
    return 0 if not failed_total else 1


if __name__ == "__main__":
    sys.exit(main())
