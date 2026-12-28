import io
import json
import tempfile
import threading
import unittest
import urllib.request
import http.cookiejar
from datetime import datetime, timedelta
from pathlib import Path

from app.main import create_app, WorkbenchServer
from app.core.http import Request, Response


class FakeReq:
    def __init__(self, body=None, ip="192.168.10.1", files=None, form=None):
        self._body = body or {}
        self.ip = ip
        self._files = files or []
        self._form = form or {}
        self.params = {}
        self.query = {}
        self.cookies = {}
        self.headers = {"Content-Type": "multipart/form-data" if files else "application/json"}
        self.ctx = {"role": "teacher"}

    def json(self):
        return self._body

    def json_or_form(self):
        return self._body

    def files(self):
        return self._files

    def form(self):
        return self._form


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.config, cls.ctx = create_app(cls.tmp.name)
        cls.ctx.config.settings["port"] = 0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def call(self, method, path, body=None, ip="192.168.10.1", files=None, form=None, auth="teacher"):
        fn, params, route_auth = self.ctx.router.match(method, path)
        self.assertIsNotNone(fn)
        req = FakeReq(body, ip, files, form)
        req.params = params
        if auth != "teacher":
            req.ctx = None
        result = fn(req)
        return result.data if isinstance(result, Response) else result

    def test_full_workflow(self):
        # 1. 班级、名单与座位
        c1 = self.call("POST", "/api/v1/teacher/classes", {"name": "测试一班"})
        self.call("POST", f"/api/v1/teacher/classes/{c1['id']}/students", {"name": "张三"})
        self.call("POST", f"/api/v1/teacher/classes/{c1['id']}/students", {"name": "李四"})
        for n in ("王五", "赵六"):
            self.call("POST", f"/api/v1/teacher/classes/{c1['id']}/students", {"name": n})
        room = self.call("POST", "/api/v1/teacher/rooms", {"name": "测试机房", "rows": 2, "cols": 2, "corridors": []})
        cid, rid = c1["id"], room["id"]
        preview = self.call("POST", "/api/v1/teacher/ip-plans/preview", {"room_id": rid, "start_ip": "192.168.10.1", "end_ip": "192.168.10.4", "method": "row"})
        self.assertEqual(len(preview["mappings"]), 4)
        self.assertEqual(preview["mappings"][1]["row"], 1)
        plan = self.call("POST", "/api/v1/teacher/ip-plans", {"room_id": rid, "name": "正式", "start_ip": "192.168.10.1", "end_ip": "192.168.10.4", "method": "row"})
        self.call("POST", f"/api/v1/teacher/ip-plans/{plan['id']}/activate")
        self.call("POST", "/api/v1/teacher/seating/auto", {"class_id": cid, "room_id": rid})
        view = self.ctx.modules.modules["seating"].seating_view(type("Q", (), {"query": {"class_id": str(cid), "room_id": str(rid)}})())
        self.assertEqual(len(view["assignments"]), 4)

        # 2. IP 核对试用不影响正式方案，并开签到
        self.call("POST", f"/api/v1/teacher/ip-plans/{plan['id']}/trial")
        trial = self.call("GET", "/api/v1/student/context", ip="192.168.10.3", auth="public")
        self.assertEqual(trial["mode"], "trial")
        self.assertEqual(trial["seat"]["row_no"], 2)
        self.call("POST", "/api/v1/teacher/ip-plans/stop-trial")
        lesson = self.call("POST", "/api/v1/teacher/lessons", {"class_id": cid, "room_id": rid, "late_after_minutes": 30})
        lid = lesson["lesson"]["id"]
        command = self.call("GET", f"/api/v1/teacher/lessons/{lid}")["lesson"]["command"]
        result = self.call("POST", "/api/v1/student/attendance/checkin", {"command": command}, ip="192.168.10.1", auth="public")
        self.assertEqual(result["status"], "已签到")
        with self.assertRaises(Exception):
            self.call("POST", "/api/v1/student/attendance/checkin", {"command": "000000"}, ip="192.168.10.2", auth="public")

        # 3. 作业风控：100MB、单次3个、累计5个、30秒间隔与教师增额
        hw = self.call("POST", "/api/v1/teacher/homework", {"title": "实验报告", "class_id": cid, "allowed_exts": ["txt", "zip"], "max_file_mb": 100, "max_per_upload": 3, "max_total_files": 5, "min_interval_sec": 30})
        hwid = hw["id"]
        f = lambda n: {"field": "files", "filename": n, "data": b"hello"}
        r1 = self.call("POST", f"/api/v1/student/homework/{hwid}/submit", files=[f("1.txt"), f("2.txt")], ip="192.168.10.1", auth="public")
        self.assertEqual(r1["version"], 1)
        with self.assertRaises(Exception) as ctx:
            self.call("POST", f"/api/v1/student/homework/{hwid}/submit", files=[f("3.txt")], ip="192.168.10.1", auth="public")
        self.assertIn("频繁", str(ctx.exception))
        stu1 = self.ctx.db.one("SELECT id FROM students WHERE class_id=? AND name='张三'", (cid,))
        self.call("POST", f"/api/v1/teacher/homework/{hwid}/quota", {"student_id": stu1["id"], "reset_interval": True})
        r2 = self.call("POST", f"/api/v1/student/homework/{hwid}/submit", files=[f("3.txt"), f("4.txt")], ip="192.168.10.1", auth="public")
        self.assertEqual(r2["version"], 2)
        with self.assertRaises(Exception) as ctx2:
            self.call("POST", f"/api/v1/student/homework/{hwid}/submit", files=[f("5.txt"), f("6.txt")], ip="192.168.10.1", auth="public")
        # 累计文件数尚余1但默认30秒间隔尚未重置，先给额度并跳过间隔
        self.call("POST", f"/api/v1/teacher/homework/{hwid}/quota", {"student_id": stu1["id"], "extra_files": 0, "reset_interval": True})
        r3 = self.call("POST", f"/api/v1/student/homework/{hwid}/submit", files=[f("5.txt")], ip="192.168.10.1", auth="public")
        self.assertEqual(r3["version"], 3)
        self.call("POST", f"/api/v1/teacher/homework/{hwid}/quota", {"student_id": stu1["id"], "reset_interval": True})
        with self.assertRaises(Exception):
            self.call("POST", f"/api/v1/student/homework/{hwid}/submit", files=[f("6.txt")], ip="192.168.10.1", auth="public")
        self.assertNotIn("student_id", self.ctx.db.query("PRAGMA table_info(submission_files)")[0] and {})  # 数据表存在

        # 4. 四种题型、自动评分、答案与排名手动发布
        qids = []
        samples = [
            {"type": "单选题", "stem": "1+1=?", "options": "A.1|B.2|C.3", "answers": "B", "score": 2, "chapter": "数学"},
            {"type": "判断题", "stem": "太阳东升西落", "answers": "对", "score": 2},
            {"type": "多选题", "stem": "偶数有哪些", "options": "A.2|B.3|C.4", "answers": "A,C", "score": 3},
            {"type": "填空题", "stem": "缩写", "answers": "WWW|www", "score": 3},
        ]
        for s in samples:
            qids.append(self.call("POST", "/api/v1/teacher/questions", s)["id"])
        now = datetime.now()
        exam = self.call("POST", "/api/v1/teacher/exams", {"title": "测试考试", "class_ids": [cid], "question_ids": qids, "start_at": (now - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S"), "end_at": (now + timedelta(minutes=20)).strftime("%Y-%m-%d %H:%M:%S"), "duration_minutes": 10, "show_score_on_submit": True, "shuffle_questions": True, "shuffle_options": True})
        eid = exam["exam"]["id"]
        paper = self.call("GET", f"/api/v1/student/exams/{eid}/paper", ip="192.168.10.1", auth="public")
        self.assertEqual(len(paper["questions"]), 4)
        by_type = {q["type"]: q["id"] for q in paper["questions"]}
        ans = {str(by_type["单选题"]): ["B"], str(by_type["判断题"]): ["A"], str(by_type["多选题"]): ["A", "C"], str(by_type["填空题"]): ["www"]}
        self.call("POST", f"/api/v1/student/exams/{eid}/save", {"answers": ans}, ip="192.168.10.1", auth="public")
        done = self.call("POST", f"/api/v1/student/exams/{eid}/submit", {"answers": ans}, ip="192.168.10.1", auth="public")
        self.assertEqual(done["score"], 10)
        self.assertIsNone(done["rank"])
        self.ctx.db.execute("UPDATE exams SET end_at=? WHERE id=?", ((now - timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S"), eid))
        self.call("POST", f"/api/v1/teacher/exams/{eid}/publish", {"answers": True, "rank": True})
        result2 = self.call("GET", f"/api/v1/student/exams/{eid}/result", ip="192.168.10.1", auth="public")
        self.assertEqual(result2["rank"], 1)
        self.assertIn("correct_answer", result2["items"][0])

        # 5. 一致性备份
        info = self.call("POST", "/api/v1/teacher/backups")
        self.assertTrue((Path(self.tmp.name) / "backups" / info["filename"]).exists())

    def test_multi_room_view_isolated(self):
        cls = self.call("POST", "/api/v1/teacher/classes", {"name": "多教室隔离班"})
        self.call("POST", f"/api/v1/teacher/classes/{cls['id']}/students", {"name": "测试学生"})
        room_a = self.call("POST", "/api/v1/teacher/rooms", {"name": "隔离机房A", "rows": 1, "cols": 2, "corridors": [], "podium_position": "bottom"})
        self.assertEqual(room_a["podium_position"], "bottom")
        updated_room = self.call("PUT", f"/api/v1/teacher/rooms/{room_a['id']}", {"podium_position": "top"})
        self.assertEqual(updated_room["podium_position"], "top")
        room_b = self.call("POST", "/api/v1/teacher/rooms", {"name": "隔离机房B", "rows": 1, "cols": 2, "corridors": []})
        cid = cls["id"]
        self.call("POST", "/api/v1/teacher/seating/auto", {"class_id": cid, "room_id": room_a["id"]})
        seating = self.ctx.modules.modules["seating"]
        view = lambda rid: seating.seating_view(type("Q", (), {"query": {"class_id": str(cid), "room_id": str(rid)}})())
        self.assertEqual(len(view(room_a["id"])["assignments"]), 1)
        self.assertEqual(len(view(room_b["id"])["assignments"]), 0)
        self.assertEqual(len(view(room_b["id"])["pending_students"]), 1)
        self.call("POST", "/api/v1/teacher/seating/auto", {"class_id": cid, "room_id": room_b["id"]})
        self.assertEqual(len(view(room_a["id"])["assignments"]), 0)
        self.assertEqual(len(view(room_b["id"])["assignments"]), 1)
        self.assertEqual(self.ctx.db.one("SELECT COUNT(*) AS n FROM seat_assignments WHERE class_id=?", (cid,))["n"], 1)


class HttpSmokeTests(unittest.TestCase):
    def test_http_login_static_and_health(self):
        tmp = tempfile.TemporaryDirectory()
        config, ctx = create_app(tmp.name)
        server = WorkbenchServer(("127.0.0.1", 0), ctx)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urllib.request.urlopen(base + "/api/v1/health", timeout=5) as r:
                self.assertEqual(json.loads(r.read())["status"], "ok")
            with urllib.request.urlopen(base + "/teacher", timeout=5) as r:
                self.assertIn(b"<!doctype html>", r.read().lower())
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            req = urllib.request.Request(base + "/api/v1/auth/login", data=json.dumps({"username": "admin", "password": "admin123"}).encode(), headers={"Content-Type": "application/json"}, method="POST")
            with opener.open(req, timeout=5) as r:
                self.assertEqual(json.loads(r.read())["logged_in"], True)
            with opener.open(base + "/api/v1/teacher/dashboard", timeout=5) as r:
                self.assertTrue(json.loads(r.read())["version"])
            # 真实 HTTP multipart：中文文件名、作业附件保存与下载
            cid = json.loads(opener.open(urllib.request.Request(base + "/api/v1/teacher/classes", data=json.dumps({"name": "HTTP班"}).encode(), headers={"Content-Type": "application/json"})).read())["id"]
            bd = "----WorkBenchBoundary42"
            body = (f"--{bd}\r\nContent-Disposition: form-data; name=\"payload\"\r\n\r\n" + json.dumps({"title": "中文上传测试", "class_id": cid}) + f"\r\n--{bd}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"中文报告.txt\"\r\nContent-Type: text/plain\r\n\r\n你好作业\r\n--{bd}--\r\n").encode("utf-8")
            hw = json.loads(opener.open(urllib.request.Request(base + "/api/v1/teacher/homework", data=body, headers={"Content-Type": f"multipart/form-data; boundary={bd}"})).read())
            self.assertEqual(hw["attachments"][0]["filename"], "中文报告.txt")
            with opener.open(base + f"/api/v1/files/homework/{hw['attachments'][0]['id']}?kind=attachment") as dl:
                self.assertEqual(dl.read().decode("utf-8"), "你好作业")
        finally:
            server.shutdown()
            server.server_close()
            tmp.cleanup()


class ProcessLifecycleTests(unittest.TestCase):
    def test_real_server_stop_token_triggers_exit_backup(self):
        import os, socket, subprocess, sys, time
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as data_dir:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = dict(os.environ, TW_DATA_DIR=data_dir, PYTHONUNBUFFERED="1")
            proc = subprocess.Popen([sys.executable, str(root / "scripts" / "runner.py"), "serve", "--port", str(port)], cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                base = f"http://127.0.0.1:{port}"
                deadline = time.time() + 12
                while time.time() < deadline:
                    try:
                        with urllib.request.urlopen(base + "/api/v1/health", timeout=1):
                            break
                    except Exception:
                        time.sleep(0.2)
                token_path = Path(data_dir) / "stop.token"
                self.assertTrue(token_path.exists())
                token = token_path.read_text().strip()
                req = urllib.request.Request(base + "/api/v1/system/stop", data=json.dumps({"token": token}).encode(), headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=5) as r:
                    self.assertTrue(json.loads(r.read())["stopping"])
                self.assertEqual(proc.wait(timeout=20), 0)
                backups = list((Path(data_dir) / "backups").glob("*_exit.zip"))
                self.assertTrue(backups, "正常停止必须生成退出备份")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate(timeout=5)
                elif proc.stdout:
                    proc.stdout.close()


class PortAndBatchTests(unittest.TestCase):
    def test_bat_files_are_crlf_and_ascii(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("start.bat", "stop.bat", "backup.bat"):
            raw = (root / name).read_bytes()
            raw.decode("ascii")
            self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), f"{name} 必须使用 CRLF")

    def test_real_start_and_stop_bat(self):
        import os, socket, subprocess, sys, time
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as data_dir:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
            env = dict(os.environ, TW_DATA_DIR=data_dir, PYTHONUNBUFFERED="1")
            proc = subprocess.Popen(["cmd.exe", "/c", "start.bat", "--port", str(port)], cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                deadline = time.time() + 12
                while time.time() < deadline:
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=1) as r:
                            if r.headers.get("Server", "").startswith("TeacherWorkbench/"):
                                break
                    except Exception:
                        time.sleep(0.2)
                stop_result = subprocess.run(["cmd.exe", "/c", "stop.bat"], cwd=root, env=env, input="\n", text=True, capture_output=True, timeout=25)
                self.assertIn("服务已安全退出", stop_result.stdout)
                self.assertEqual(proc.wait(timeout=20), 0)
            finally:
                if proc.poll() is None:
                    proc.kill(); proc.communicate(timeout=5)
                elif proc.stdout:
                    proc.stdout.close()

    def test_default_start_avoids_occupied_port(self):
        import os, socket, subprocess, sys, time
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as data_dir:
            holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            holder.bind(("0.0.0.0", 0))
            busy_port = holder.getsockname()[1]
            holder.listen(1)
            (Path(data_dir) / "config.json").write_text(json.dumps({"port": busy_port}), encoding="utf-8")
            env = dict(os.environ, TW_DATA_DIR=data_dir, PYTHONUNBUFFERED="1")
            env.pop("TW_PORT", None); env.pop("TW_PORT_EXPLICIT", None)
            proc = subprocess.Popen([sys.executable, str(root / "scripts" / "runner.py"), "serve"], cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = time.time() + 12
                new_port = None
                while time.time() < deadline:
                    cfg = json.loads((Path(data_dir) / "config.json").read_text(encoding="utf-8"))
                    candidate = int(cfg["port"])
                    if candidate != busy_port:
                        try:
                            with urllib.request.urlopen(f"http://127.0.0.1:{candidate}/api/v1/health", timeout=1) as r:
                                if r.headers.get("Server", "").startswith("TeacherWorkbench/"):
                                    new_port = candidate; break
                        except Exception:
                            pass
                    time.sleep(0.15)
                self.assertIsNotNone(new_port, "8080或指定默认端口被占用时应自动避让")
                token = (Path(data_dir) / "stop.token").read_text().strip()
                req = urllib.request.Request(f"http://127.0.0.1:{new_port}/api/v1/system/stop", data=json.dumps({"token": token}).encode(), headers={"Content-Type": "application/json"}, method="POST")
                urllib.request.urlopen(req, timeout=5).read()
                self.assertEqual(proc.wait(timeout=20), 0)
            finally:
                holder.close()
                if proc.poll() is None:
                    proc.kill(); proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
