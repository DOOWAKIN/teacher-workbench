import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from datetime import datetime
from pathlib import Path

from ...core.db import now_iso
from ...core.http import ApiError
from ... import __version__


class SystemModule:
    name = "system"
    version = "1.0.0"

    def register(self, ctx):
        self.ctx = ctx
        self.backup_lock = threading.Lock()
        ctx.on_backup = self.create_backup
        r = ctx.router
        r.add("GET", "/api/v1/teacher/dashboard", self.dashboard, "teacher")
        r.add("POST", "/api/v1/teacher/password", self.change_password, "teacher")
        r.add("GET", "/api/v1/teacher/modules", self.module_list, "teacher")
        r.add("GET", "/api/v1/teacher/audit-logs", self.audit_logs, "teacher")
        r.add("GET", "/api/v1/teacher/backups", self.list_backups, "teacher")
        r.add("POST", "/api/v1/teacher/backups", self.create_backup_route, "teacher")
        r.add("GET", "/api/v1/teacher/usb-targets", self.usb_targets, "teacher")
        r.add("POST", "/api/v1/teacher/backups/copy-usb", self.copy_to_usb, "teacher")

    def dashboard(self, req):
        c = self.ctx.db.one
        return {
            "classes": c("SELECT COUNT(*) n FROM classes")["n"],
            "students": c("SELECT COUNT(*) n FROM students")["n"],
            "homeworks": c("SELECT COUNT(*) n FROM homeworks")["n"],
            "exams": c("SELECT COUNT(*) n FROM exams")["n"],
            "active_lesson": self.ctx.active_lesson(),
            "trial_plan_id": self.ctx.db.get_setting("trial_plan_id"),
            "version": __version__,
        }

    def change_password(self, req):
        p = req.json()
        self.ctx.change_password(p.get("old_password", ""), p.get("new_password", ""))
        return {"changed": True}

    def module_list(self, req):
        return self.ctx.modules.manifest()

    def audit_logs(self, req):
        return self.ctx.db.query("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 200")

    def create_backup(self, reason="manual"):
        with self.backup_lock:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
            name = f"backup_{stamp}_{reason}.zip".replace(":", "-")
            target = self.ctx.config.backup_dir / name
            tmp_fd, tmp_name = tempfile.mkstemp(suffix=".db")
            os.close(tmp_fd)
            tmp_path = Path(tmp_name)
            try:
                source = sqlite3.connect(self.ctx.db.path)
                dest = sqlite3.connect(tmp_path)
                source.backup(dest)
                dest.close()
                source.close()
                manifest = {}
                with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
                    z.write(tmp_path, "database/workbench.db")
                    manifest["database/workbench.db"] = hashlib.sha256(tmp_path.read_bytes()).hexdigest()
                    if self.ctx.config.config_path.exists():
                        z.write(self.ctx.config.config_path, "config.json")
                        manifest["config.json"] = hashlib.sha256(self.ctx.config.config_path.read_bytes()).hexdigest()
                    for file in self.ctx.config.upload_dir.rglob("*"):
                        if file.is_file():
                            arc = "uploads/" + file.relative_to(self.ctx.config.upload_dir).as_posix()
                            z.write(file, arc)
                            manifest[arc] = hashlib.sha256(file.read_bytes()).hexdigest()
                    z.writestr("manifest.json", json.dumps({"created_at": now_iso(), "reason": reason, "version": 1, "files": manifest}, ensure_ascii=False, indent=2))
            finally:
                tmp_path.unlink(missing_ok=True)
            keep = int(self.ctx.config.settings.get("backup_keep", 10))
            files = sorted(self.ctx.config.backup_dir.glob("backup_*.zip"), reverse=True)
            for old in files[max(1, keep):]:
                old.unlink(missing_ok=True)
            self.ctx.audit("system", "backup.created", name)
            return {"filename": name, "size": target.stat().st_size}

    def create_backup_route(self, req):
        return self.create_backup("manual")

    def list_backups(self, req):
        result = []
        for p in sorted(self.ctx.config.backup_dir.glob("backup_*.zip"), reverse=True):
            result.append({"filename": p.name, "size": p.stat().st_size, "modified": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")})
        return result

    def usb_targets(self, req):
        targets = []
        if os.name == "nt":
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            n = ctypes.windll.kernel32.GetLogicalDriveStringsW(1023, buf)
            drives = [d for d in bytes(buf.raw[: n * 2]).decode("utf-16-le").split("\x00") if d]
            for d in drives:
                if ctypes.windll.kernel32.GetDriveTypeW(d) == 2:
                    targets.append({"path": d, "label": f"U 盘/移动盘 {d}"})
        else:
            for base in (Path("/media") / (os.environ.get("USER") or ""), Path("/run/media") / (os.environ.get("USER") or ""), Path("/mnt")):
                if base.exists():
                    for p in base.iterdir():
                        if p.is_dir() and os.access(p, os.W_OK):
                            targets.append({"path": str(p), "label": f"可移动目录 {p}"})
        return targets

    def copy_to_usb(self, req):
        p = req.json()
        filename, target_dir = p.get("filename", ""), Path(p.get("target_dir", ""))
        source = (self.ctx.config.backup_dir / filename).resolve()
        if source.parent != self.ctx.config.backup_dir.resolve() or not source.exists() or not target_dir.is_dir():
            raise ApiError("备份文件或目标目录无效")
        target = target_dir / filename
        shutil.copy2(source, target)
        with zipfile.ZipFile(target) as z:
            manifest = json.loads(z.read("manifest.json"))
            for arc, digest in manifest["files"].items():
                if hashlib.sha256(z.read(arc)).hexdigest() != digest:
                    raise ApiError("U 盘文件完整性校验失败，请重试", 500)
        return {"copied": True, "path": str(target), "verified": True}
