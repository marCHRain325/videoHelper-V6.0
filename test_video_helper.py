# -*- coding: utf-8 -*-
"""用本地 mock 服务验证 videoHelper.py 的完整流程（不访问真实雨课堂）。"""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import videoHelper


class State:
    def __init__(self):
        self.duration = {"2001": 15.0, "2002": 12.0, "2003": 20.0}
        self.length_known = {"2001": True, "2002": False, "2003": True}
        self.max_cp = {}
        self.completed = {}
        self.heartbeats = []
        self.requests = []
        self.rate_limited_once = False
        self.auth_required = False
        self.logged_in = False


STATE = State()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, obj, status=200, raw=None):
        body = raw if raw is not None else json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        STATE.requests.append(("GET", self.path, dict(self.headers)))
        if path == "/v2/api/web/courses/list":
            if STATE.auth_required and not STATE.logged_in:
                self._send({"errcode": 401000, "errmsg": "Session not exists"}, 401)
                return
            self._send({"errcode": 0, "data": {"list": [{
                "name": "测试课程", "classroom_id": 1001,
                "course": {"university_id": 1000},
            }]}})
        elif path == "/v2/api/web/userinfo":
            self._send({"errcode": 0, "data": [{"user_id": 555}]})
        elif path == "/mooc-api/v1/lms/learn/course/chapter":
            self._send({"success": True, "data": {"course_chapter": [{
                "id": 1, "name": "第一章", "section_leaf_list": [
                    {"leaf_type": 0, "id": 2001, "name": "视频A"},
                    {"leaf_type": 1, "id": 10, "name": "小节", "leaf_list": [
                        {"leaf_type": 0, "id": 2002, "name": "视频B"},
                        {"leaf_type": 6, "id": 3001, "name": "作业"},
                    ]},
                ]}]}})
        elif path == "/v2/api/web/logs/learn/1001":
            self._send({"errcode": 0, "data": {"activities": [{"courseware_id": 9}]}})
        elif path == "/c27/online_courseware/xty/kls/pub_news/9/":
            self._send({"success": True, "data": {"content_info": [{
                "section_list": [{"leaf_list": [
                    {"leaf_type": 0, "id": 2003, "name": "视频C"},
                    {"leaf_type": 0, "id": 2001, "name": "视频A(重复)"},
                ]}]
            }]}})
        elif path.startswith("/mooc-api/v1/lms/learn/leaf_info/"):
            vid = path.rstrip("/").split("/")[-1]
            info = {
                "success": True,
                "data": {
                    "id": int(vid),
                    "course_id": 9001,
                    "sku_id": 777,
                    "university_id": 1000,
                    "content_info": {"name": "视频" + vid,
                                     "media": {"ccid": 8000 + int(vid) % 100,
                                               "duration": STATE.duration.get(vid, 0) if STATE.length_known.get(vid, True) else 0}},
                },
            }
            if vid != "2003":  # 故意留一个视频不返回 user_id，走 userinfo 兜底
                info["data"]["user_id"] = 555
            self._send(info)
        elif path == "/video-log/get_video_watch_progress/":
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            vid = q.get("video_id", [""])[0]
            length = STATE.duration.get(vid, 0) if STATE.length_known.get(vid, True) else 0
            if STATE.max_cp.get(vid, 0) > 0:
                STATE.length_known[vid] = True
                length = STATE.duration.get(vid, 0)
            cp = STATE.max_cp.get(vid, 0.0)
            rate = min(1.0, cp / length) if length else 0.0
            self._send({"success": True, "data": {str(vid): {
                "completed": 1 if STATE.completed.get(vid) else 0,
                "rate": rate, "video_length": length,
                "watch_length": cp, "last_point": cp,
            }}})
        else:
            self._send({"success": False, "msg": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        path = self.path.split("?")[0]
        STATE.requests.append(("POST", self.path, dict(self.headers)))
        if path != "/video-log/heartbeat/":
            self._send({"success": False, "msg": "not found"}, 404)
            return
        if not STATE.rate_limited_once:
            STATE.rate_limited_once = True
            self._send({}, raw=b"Expected available in 0.2 second")
            return
        if (self.headers.get("x-csrftoken") != "test-csrf"
                or self.headers.get("uv-id") != "1000"
                or self.headers.get("classroom-id") != "1001"):
            self._send({"success": False, "msg": "bad headers"}, 400)
            return
        payload = json.loads(raw.decode("utf-8"))
        for beat in payload.get("heart_data", []):
            vid = str(beat.get("v"))
            STATE.heartbeats.append(beat)
            required = ["i", "et", "p", "n", "lob", "cp", "fp", "tp", "sp", "ts",
                        "u", "c", "v", "skuid", "classroomid", "cc", "d",
                        "pg", "sq", "t", "cards_id", "slide", "v_url"]
            missing = [k for k in required if k not in beat]
            if missing:
                self._send({"success": False, "msg": "missing " + ",".join(missing)}, 400)
                return
            if beat["et"] == "videoend":
                STATE.completed[vid] = True
            STATE.max_cp[vid] = max(STATE.max_cp.get(vid, 0.0), float(beat["cp"]))
        self._send({"success": True})


class VideoHelperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = "http://127.0.0.1:%d" % cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        global STATE
        STATE = State()
        # 避免本地 mock 被系统代理接管
        videoHelper.session.trust_env = False
        videoHelper.BASE = self.base
        videoHelper.csrftoken = "test-csrf"
        videoHelper.sessionid = "test-session"
        videoHelper.UV_ID = "0"
        videoHelper.COOKIE_FILE = "nonexistent_cookies_test.json"

    def test_full_flow(self):
        rc = videoHelper.main(["--all", "--base", self.base])
        self.assertEqual(rc, 0)
        # 3 个视频（2001/2002 来自章节递归，2003 由学习日志 pub_news 补充）
        for vid in ("2001", "2002", "2003"):
            self.assertTrue(STATE.completed.get(vid), "视频 %s 未被标记完成" % vid)
        # 2002 的时长只能从进度接口补齐
        v2002 = [b for b in STATE.heartbeats if b["v"] == 2002]
        self.assertTrue(any(b["et"] == "videoend" for b in v2002))
        self.assertAlmostEqual(max(b["cp"] for b in v2002), 12.0)
        # 心跳关键字段
        first = STATE.heartbeats[0]
        self.assertEqual(first["u"], 555)
        self.assertEqual(first["c"], 9001)
        self.assertEqual(first["skuid"], 777)
        self.assertEqual(str(first["classroomid"]), "1001")
        # 心跳事件类型齐全
        ets = {b["et"] for b in STATE.heartbeats}
        self.assertTrue({"loadeddata", "play", "heartbeat", "videoend"} <= ets)

    def test_skip_finished(self):
        STATE.completed["2001"] = True
        STATE.max_cp["2001"] = STATE.duration["2001"]
        rc = videoHelper.main(["--all", "--base", self.base])
        self.assertEqual(rc, 0)
        # 2001 不应再发送心跳
        self.assertFalse(any(b["v"] == 2001 for b in STATE.heartbeats))
        self.assertTrue(STATE.completed.get("2002"))
        self.assertTrue(STATE.completed.get("2003"))

    def test_auto_qr_login_when_session_invalid(self):
        STATE.auth_required = True
        STATE.logged_in = False
        called = {"n": 0}

        def fake_login(timeout=300):
            called["n"] += 1
            STATE.logged_in = True
            return True

        with mock.patch.object(videoHelper, "qr_login", side_effect=fake_login):
            rc = videoHelper.main(["--dry-run", "--base", self.base])
        self.assertEqual(rc, 0)
        self.assertEqual(called["n"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
