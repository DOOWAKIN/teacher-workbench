import ipaddress
import json
from datetime import datetime, timedelta

from .core.db import now_iso
from .core.http import ApiError
from .core.security import hash_password, verify_password, SessionStore


class AppContext:
    def __init__(self, config, db, router, events, modules):
        self.config, self.db, self.router = config, db, router
        self.events, self.modules = events, modules
        self.sessions = SessionStore(db, config.settings["session_hours"])
        if not db.get_setting("teacher_password_hash"):
            db.set_setting("teacher_password_hash", hash_password(config.settings["teacher_password"]))
        self.graders = {}

    def register_grader(self, question_type, fn):
        self.graders[question_type] = fn

    def audit(self, actor, action, detail="", ip=""):
        try:
            self.db.execute("INSERT INTO audit_logs(actor,action,detail,ip,created_at) VALUES(?,?,?,?,?)", (actor, action, str(detail)[:1000], ip, now_iso()))
        except Exception:
            pass

    def teacher_login(self, username, password):
        if username != self.config.settings["teacher_username"]:
            raise ApiError("用户名或密码错误", 401, "LOGIN_FAILED")
        encoded = self.db.get_setting("teacher_password_hash")
        if not verify_password(password, encoded):
            raise ApiError("用户名或密码错误", 401, "LOGIN_FAILED")
        return self.sessions.create("teacher", {"username": username})

    def change_password(self, old_password, new_password):
        if len(new_password) < 8:
            raise ApiError("新密码至少 8 位")
        encoded = self.db.get_setting("teacher_password_hash")
        if not verify_password(old_password, encoded):
            raise ApiError("原密码错误", 403)
        self.db.set_setting("teacher_password_hash", hash_password(new_password))

    @staticmethod
    def disabled_set(room):
        raw = json.loads(room.get("disabled") or "[]")
        result = set()
        for item in raw:
            if isinstance(item, str) and "," in item:
                a, b = item.split(",", 1)
                result.add((int(a), int(b)))
            elif isinstance(item, (list, tuple)) and len(item) == 2:
                result.add((int(item[0]), int(item[1])))
        return result

    def ordered_cells(self, room, method="row", corner="top-left", exclude_disabled=True):
        corridors = set(int(x) for x in json.loads(room.get("corridors") or "[]"))
        disabled = self.disabled_set(room) if exclude_disabled else set()
        rows = list(range(1, int(room["rows"]) + 1))
        cols = list(range(1, int(room["cols"]) + 1))
        parts = corner.split("-")
        vertical = parts[0] if parts else "top"
        horizontal = parts[1] if len(parts) > 1 else "left"
        if vertical == "bottom":
            rows.reverse()
        if horizontal == "right":
            cols.reverse()
        cells = []
        if method.startswith("col"):
            for ci, c in enumerate(cols):
                rr = list(rows)
                if "snake" in method and ci % 2 == 1:
                    rr.reverse()
                cells.extend((r, c) for r in rr)
        else:
            for ri, r in enumerate(rows):
                cc = list(cols)
                if "snake" in method and ri % 2 == 1:
                    cc.reverse()
                cells.extend((r, c) for c in cc)
        # 走廊本身不是座位；普通跨走廊排布仍保持行列顺序
        return [(r, c) for r, c in cells if (r, c) not in disabled]

    @staticmethod
    def ip_list(start, end):
        try:
            a, b = ipaddress.IPv4Address(start.strip()), ipaddress.IPv4Address(end.strip())
        except Exception:
            raise ApiError("起始或结束 IPv4 地址不合法")
        if int(b) < int(a):
            raise ApiError("结束 IP 必须大于或等于起始 IP")
        if int(b) - int(a) > 65535:
            raise ApiError("单次 IP 范围不能超过 65536 个地址")
        return [str(ipaddress.IPv4Address(i)) for i in range(int(a), int(b) + 1)]

    def build_ip_plan(self, payload, room):
        method = payload.get("method", "row")
        if method not in ("row", "col", "row_snake", "col_snake"):
            raise ApiError("排布方式只支持按行、按列及其蛇形方式")
        corner = payload.get("start_corner", "top-left")
        if corner not in ("top-left", "top-right", "bottom-left", "bottom-right"):
            raise ApiError("起始角不合法")
        ips = self.ip_list(payload.get("start_ip", ""), payload.get("end_ip", ""))
        excludes = payload.get("exclude_ips", [])
        if isinstance(excludes, str):
            excludes = [x.strip() for x in excludes.replace("，", ",").replace("\n", ",").split(",") if x.strip()]
        exclude_set = set()
        for ip in excludes:
            try:
                exclude_set.add(str(ipaddress.IPv4Address(ip)))
            except Exception:
                raise ApiError(f"排除 IP 不合法: {ip}")
        ips = [ip for ip in ips if ip not in exclude_set]
        cells = self.ordered_cells(room, method, corner)
        if len(ips) != len(cells):
            raise ApiError(f"可用 IP 为 {len(ips)} 个，可分配座位为 {len(cells)} 个，数量不一致；请调整范围或排除地址", 400, "IP_SEAT_MISMATCH", {"ip_count": len(ips), "seat_count": len(cells)})
        seat_map = {(s["row_no"], s["col_no"]): s["id"] for s in self.db.query("SELECT id,row_no,col_no FROM seats WHERE room_id=?", (room["id"],))}
        return [{"ip": ip, "seat_id": seat_map[cell], "row": cell[0], "col": cell[1]} for ip, cell in zip(ips, cells)]

    def active_lesson(self):
        aid = self.db.get_setting("active_lesson_id")
        if aid:
            row = self.db.one("SELECT * FROM lessons WHERE id=? AND status IN ('签到中','上课中')", (aid,))
            if row:
                return row
        return self.db.one("SELECT * FROM lessons WHERE status IN ('签到中','上课中') ORDER BY id DESC LIMIT 1")

    def seat_for_ip(self, room_id, ip, plan_id=None):
        plan_id = int(plan_id) if plan_id else None
        if not plan_id:
            active = self.db.get_setting(f"room_{room_id}_active_plan")
            plan_id = int(active) if active else None
        if not plan_id:
            return None
        return self.db.one("SELECT s.*, b.ip, b.plan_id FROM ip_bindings b JOIN seats s ON s.id=b.seat_id WHERE b.plan_id=? AND b.ip=?", (plan_id, ip))

    def student_context(self, ip):
        trial_id = self.db.get_setting("trial_plan_id")
        if trial_id:
            seat = self.db.one("SELECT s.*, b.ip FROM ip_bindings b JOIN seats s ON s.id=b.seat_id WHERE b.plan_id=? AND b.ip=?", (int(trial_id), ip))
            return {"mode": "trial", "ip": ip, "seat": seat, "seat_label": f"第 {seat['row_no']} 行第 {seat['col_no']} 列" if seat else None}
        lesson = self.active_lesson()
        if not lesson:
            return {"mode": "idle", "ip": ip, "seat": None}
        seat = self.seat_for_ip(lesson["room_id"], ip)
        assignment = None
        student = None
        if seat:
            assignment = self.db.one("SELECT a.*, st.name FROM seat_assignments a JOIN students st ON st.id=a.student_id WHERE a.class_id=? AND a.seat_id=?", (lesson["class_id"], seat["id"]))
            if assignment:
                student = {"id": assignment["student_id"], "name": assignment["name"]}
        return {
            "mode": "lesson", "ip": ip, "lesson": {"id": lesson["id"], "title": lesson["title"], "status": lesson["status"], "class_id": lesson["class_id"]},
            "class": self.db.one("SELECT id,name FROM classes WHERE id=?", (lesson["class_id"],)),
            "seat": seat, "seat_label": f"第 {seat['row_no']} 行第 {seat['col_no']} 列" if seat else None, "student": student,
        }
