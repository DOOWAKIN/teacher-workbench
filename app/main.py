import json
import os
import secrets
import signal
import socket
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .context import AppContext
from .core.config import APP_ROOT, Config
from .core.db import Database
from .core.events import EventBus
from .core.http import ApiError, Request, Response, Router
from .core.modules import ModuleRegistry
from .modules.attendance import AttendanceModule
from .modules.classes import ClassesModule
from .modules.exams import ExamsModule
from .modules.homework import HomeworkModule
from .modules.seating import SeatingModule
from .modules.system import SystemModule

BUILTIN_MODULES = [ClassesModule, SeatingModule, AttendanceModule, HomeworkModule, ExamsModule, SystemModule]
STATIC_ROOT = APP_ROOT / "static"


def lan_ips():
    found = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        found.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for item in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not item.startswith("127."):
                found.add(item)
    except Exception:
        pass
    return sorted(found) or ["127.0.0.1"]


class WorkbenchServer(ThreadingHTTPServer):
    daemon_threads = True
    # Windows 的 SO_REUSEADDR 允许多个进程绑定同一端口并分流连接，必须关闭。
    allow_reuse_address = False

    def __init__(self, address, ctx):
        self.ctx = ctx
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"TeacherWorkbench/{__version__}"

    def log_message(self, fmt, *args):
        # 保留简明访问日志，写入数据目录
        line = f"{self.log_date_time_string()} {self.client_address[0]} {fmt % args}\n"
        try:
            with (self.server.ctx.config.log_dir / "access.log").open("a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def do_PUT(self):
        self.handle_request()

    def do_DELETE(self):
        self.handle_request()

    def send_response_obj(self, resp, req=None):
        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(resp.body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in resp.headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(resp.body)

    def handle_request(self):
        req = Request(self)
        req.ctx = None
        try:
            # 本机停止脚本专用接口，使用随机 stop token，不暴露给学生
            if req.path == "/api/v1/system/stop" and req.method == "POST":
                expected = (self.server.ctx.config.data_dir / "stop.token").read_text().strip() if (self.server.ctx.config.data_dir / "stop.token").exists() else ""
                if req.ip not in ("127.0.0.1", "::1") or not expected or req.json().get("token") != expected:
                    raise ApiError("无权停止服务", 403)
                self.send_response_obj(Response({"stopping": True}))
                threading.Thread(target=self.server.ctx.stop_callback, daemon=True).start()
                return
            found = self.server.ctx.router.match(req.method, req.path)
            if found:
                fn, params, auth = found
                req.params = params
                token = req.cookies.get("TW_SESSION")
                session = self.server.ctx.sessions.get(token)
                req.ctx = session
                if auth == "teacher" and (not session or session["role"] != "teacher"):
                    raise ApiError("请先登录教师端", 401, "UNAUTHORIZED")
                result = fn(req)
                resp = result if isinstance(result, Response) else Response(result)
            else:
                if req.method in ("GET", "HEAD"):
                    resp = self.serve_static(req.path)
                    if resp is not None:
                        self.send_response_obj(resp, req)
                        return
                raise ApiError("接口不存在", 404, "NOT_FOUND")
        except ApiError as exc:
            payload = {"ok": False, "error": exc.code, "message": exc.message}
            if exc.details is not None:
                payload["details"] = exc.details
            resp = Response(payload, exc.status)
        except BrokenPipeError:
            return
        except Exception as exc:
            detail = traceback.format_exc()
            try:
                with (self.server.ctx.config.log_dir / "error.log").open("a", encoding="utf-8") as f:
                    f.write(detail + "\n")
            except Exception:
                pass
            print(detail, file=sys.stderr)
            resp = Response({"ok": False, "error": "INTERNAL_ERROR", "message": f"服务器处理失败：{exc}"}, 500)
        # 登录接口附带 Cookie
        try:
            extra_headers = []
            if req.path == "/api/v1/auth/login" and req.method == "POST" and resp.status == 200 and isinstance(resp.data, dict) and resp.data.get("_token"):
                token = resp.data.pop("_token")
                resp.body = json.dumps(resp.data, ensure_ascii=False).encode("utf-8")
                extra_headers.append(("Set-Cookie", f"TW_SESSION={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={int(self.server.ctx.config.settings['session_hours'])*3600}"))
            resp.headers.extend(extra_headers)
        except Exception:
            pass
        self.send_response_obj(resp, req)

    def serve_static(self, path):
        if path == "/favicon.ico":
            return Response(b"", status=204)
        routes = {"/": "index.html", "/teacher": "teacher.html", "/teacher/": "teacher.html", "/student": "student.html", "/student/": "student.html", "/seat-check": "seat-check.html"}
        relative = routes.get(path)
        if relative is None and path.startswith("/static/"):
            relative = path[len("/static/"):]
        if relative is None:
            return None
        target = (STATIC_ROOT / relative).resolve()
        if STATIC_ROOT.resolve() not in target.parents and target != STATIC_ROOT.resolve():
            raise ApiError("非法路径", 400)
        if not target.is_file():
            return Response("页面不存在", 404)
        import mimetypes
        r = Response(target.read_bytes())
        r.content_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if target.suffix in (".html", ".js", ".css"):
            r.headers.append(("Cache-Control", "no-cache"))
        return r


def create_app(data_dir=None):
    config = Config(data_dir)
    db = Database(config.db_path)
    router, events, modules = Router(), EventBus(), ModuleRegistry()

    # 认证与健康检查属于系统公共接口
    ctx = AppContext(config, db, router, events, modules)

    def login_clean(req):
        token = ctx.teacher_login(str(req.json().get("username", "")), str(req.json().get("password", "")))
        # 暂存 token，由外层转换为安全 Cookie
        body = Response({"logged_in": True})
        body.headers.append(("Set-Cookie", f"TW_SESSION={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={int(config.settings['session_hours'])*3600}"))
        return body

    def logout(req):
        token = req.cookies.get("TW_SESSION")
        ctx.sessions.delete(token)
        r = Response({"logged_out": True})
        r.headers.append(("Set-Cookie", "TW_SESSION=; Path=/; HttpOnly; Max-Age=0"))
        return r

    router.add("POST", "/api/v1/auth/login", login_clean, "public")
    router.add("POST", "/api/v1/auth/logout", logout, "public")
    router.add("GET", "/api/v1/auth/me", lambda req: {"username": "teacher", "role": "teacher"}, "teacher")
    router.add("GET", "/api/v1/health", lambda req: {"status": "ok", "version": __version__}, "public")

    for cls in BUILTIN_MODULES:
        modules.register(cls())
    modules.load_all(ctx)
    ctx.stop_callback = lambda: None
    return config, ctx


def open_http_server(config, ctx, explicit_port=False):
    host = str(config.settings["host"])
    preferred = int(config.settings["port"])
    candidates = [preferred] if explicit_port else list(range(preferred, preferred + 50))
    last_error = None
    for port in candidates:
        try:
            server = WorkbenchServer((host, port), ctx)
            if port != preferred:
                print(f"提示：端口 {preferred} 已被其他程序占用，已自动改用空闲端口 {port}。", flush=True)
            config.settings["port"] = port
            config.save_config()
            return server
        except OSError as exc:
            last_error = exc
    raise RuntimeError(f"无法绑定端口（尝试了 {candidates[0]}-{candidates[-1]}）：{last_error}。请释放端口或使用 --port 指定其他端口。") from last_error


def run_server(data_dir=None):
    explicit_port = os.environ.get("TW_PORT_EXPLICIT") == "1"
    config, ctx = create_app(data_dir)
    server = open_http_server(config, ctx, explicit_port=explicit_port)
    stopping = threading.Event()

    def stop_all():
        if stopping.is_set():
            return
        stopping.set()
        print("\n正在保存一致性备份并停止服务……", flush=True)
        try:
            info = ctx.on_backup("exit")
            print(f"自动备份完成：{info['filename']}", flush=True)
        except Exception as exc:
            print(f"警告：退出备份失败：{exc}", file=sys.stderr, flush=True)
        server.shutdown()

    ctx.stop_callback = stop_all

    def signal_handler(signum, frame):
        threading.Thread(target=stop_all, daemon=True).start()

    for sig_name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, sig_name):
            signal.signal(getattr(signal, sig_name), signal_handler)

    (config.data_dir / "server.pid").write_text(str(os.getpid()), encoding="utf-8")
    token = secrets.token_urlsafe(32)
    (config.data_dir / "stop.token").write_text(token, encoding="utf-8")
    print("=" * 62, flush=True)
    print(f"信息老师上课工作台 v{__version__} 已启动（PID {os.getpid()}）", flush=True)
    for ip in lan_ips():
        print(f"  教师端：http://{ip}:{config.settings['port']}/teacher", flush=True)
        print(f"  学生端：http://{ip}:{config.settings['port']}/student", flush=True)
        print(f"  座位核对：http://{ip}:{config.settings['port']}/seat-check", flush=True)
    print(f"  初始账号：{config.settings['teacher_username']}  初始密码：{config.settings['teacher_password']}（登录后请修改）", flush=True)
    print("=" * 62, flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_all()
        server.server_close()
        for name in ("server.pid", "stop.token"):
            (config.data_dir / name).unlink(missing_ok=True)


if __name__ == "__main__":
    run_server()
