"""跨平台启动、安全停止和手动备份入口。"""
import json
import os
import platform
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def find_python_info():
    print(f"Python: {sys.version.split()[0]}  架构: {platform.machine()}  系统: {platform.system()}", flush=True)


def serve(port=None):
    if port:
        os.environ["TW_PORT"] = str(port)
        os.environ["TW_PORT_EXPLICIT"] = "1"
    find_python_info()
    from app.main import run_server
    run_server()


def stop():
    from app.core.config import Config
    cfg = Config()
    token_file = cfg.data_dir / "stop.token"
    pid_file = cfg.data_dir / "server.pid"
    if not token_file.exists():
        print("未找到停止令牌：服务未通过本程序启动，或已经停止。")
        return 0
    token = token_file.read_text(encoding="utf-8").strip()
    port = int(cfg.settings.get("port", 8080))
    try:
        health = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=4)
        server_header = health.headers.get("Server", "")
        health.close()
        if not server_header.startswith("TeacherWorkbench/"):
            print(f"端口 {port} 上运行的不是本工作台（Server: {server_header}），已拒绝发送停止请求。")
            print("如果仍有本工作台的窗口在运行，请切换到该窗口按 Ctrl+C。")
            return 1
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/system/stop", data=json.dumps({"token": token}).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=8) as resp:
            print(resp.read().decode())
        print("已发送安全停止指令，正在执行退出备份，请稍候……")
    except Exception as exc:
        print(f"无法通过接口停止服务：{exc}")
        if pid_file.exists():
            print(f"服务 PID：{pid_file.read_text().strip()}。请勿强制断电，可回到运行窗口按 Ctrl+C。")
        return 1
    pid = pid_file.read_text().strip() if pid_file.exists() else ""
    for _ in range(40):
        if not pid_file.exists():
            print("服务已安全退出，备份流程完成。")
            return 0
        time.sleep(0.5)
    print("服务仍在进行备份，请查看运行窗口提示。")
    return 0


def backup():
    find_python_info()
    from app.main import create_app
    _, ctx = create_app()
    info = ctx.on_backup("manual_cli")
    print(f"备份完成：{ctx.config.backup_dir / info['filename']}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    port = None
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    if cmd == "serve":
        serve(port)
    elif cmd == "stop":
        sys.exit(stop())
    elif cmd == "backup":
        backup()
    else:
        raise SystemExit("支持命令: serve / stop / backup")
