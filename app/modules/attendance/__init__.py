import random
import sqlite3
from datetime import datetime, timedelta

from ...core.db import now_iso
from ...core.excel import to_xlsx
from ...core.http import ApiError, Response


class AttendanceModule:
    name = "attendance"
    version = "1.0.0"

    def register(self, ctx):
        self.ctx = ctx
        r = ctx.router
        r.add("GET", "/api/v1/teacher/lessons", self.list_lessons, "teacher")
        r.add("POST", "/api/v1/teacher/lessons", self.create_lesson, "teacher")
        r.add("GET", "/api/v1/teacher/lessons/:id", self.lesson_detail, "teacher")
        r.add("POST", "/api/v1/teacher/lessons/:id/status", self.change_status, "teacher")
        r.add("POST", "/api/v1/teacher/lessons/:id/command", self.refresh_command, "teacher")
        r.add("POST", "/api/v1/teacher/lessons/:id/attendance", self.manual_attendance, "teacher")
        r.add("GET", "/api/v1/teacher/lessons/:id/export", self.export_attendance, "teacher")
        r.add("GET", "/api/v1/student/attendance/candidates", self.candidates, "public")
        r.add("POST", "/api/v1/student/attendance/checkin", self.checkin, "public")

    def create_lesson(self, req):
        p = req.json()
        cid, rid = int(p.get("class_id", 0)), int(p.get("room_id", 0))
        room = self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (rid,))
        cls = self.ctx.db.one("SELECT * FROM classes WHERE id=?", (cid,))
        if not room or not cls:
            raise ApiError("班级或教室不存在", 404)
        if self.ctx.active_lesson():
            raise ApiError("已有正在进行的课次，请先结束该课次", 409)
        active_plan = self.ctx.db.get_setting(f"room_{rid}_active_plan")
        if not active_plan:
            raise ApiError("该教室尚未启用正式 IP 排布方案，请先在 IP 排布页面应用方案", 409)
        title = str(p.get("title", "")).strip() or f"{cls['name']} {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        command = str(p.get("command") or f"{random.randint(0, 999999):06d}")
        late_after = int(p.get("late_after_minutes", 10))
        ts = now_iso()
        with self.ctx.db.transaction() as con:
            lid = con.execute("INSERT INTO lessons(class_id,room_id,title,status,command,start_at,late_after_minutes,created_at) VALUES(?,?,?,'签到中',?,?,?,?)", (cid, rid, title, command, ts, late_after, ts)).lastrowid
            assigns = con.execute("SELECT a.seat_id,a.student_id,s.name FROM seat_assignments a JOIN students s ON s.id=a.student_id WHERE a.class_id=?", (cid,)).fetchall()
            for a in assigns:
                ip_row = con.execute("SELECT b.ip FROM ip_bindings b WHERE b.plan_id=? AND b.seat_id=?", (int(active_plan), a["seat_id"])).fetchone()
                con.execute("INSERT INTO lesson_seats(lesson_id,seat_id,student_id,student_name,ip) VALUES(?,?,?,?,?)", (lid, a["seat_id"], a["student_id"], a["name"], ip_row[0] if ip_row else None))
        self.ctx.db.set_setting("active_lesson_id", lid)
        self.ctx.audit("teacher", "lesson.start", title, req.ip)
        return self.lesson_detail_by_id(lid, include_command=True)

    def list_lessons(self, req):
        sql, params = "SELECT l.*,c.name AS class_name FROM lessons l JOIN classes c ON c.id=l.class_id", []
        if req.query.get("class_id"):
            sql += " WHERE l.class_id=?"
            params.append(int(req.query["class_id"]))
        sql += " ORDER BY l.id DESC LIMIT 200"
        rows = self.ctx.db.query(sql, params)
        for row in rows:
            row["stats"] = self.stats_for(row["id"])
            row.pop("command", None)
        return rows

    def stats_for(self, lid):
        rows = self.ctx.db.query("SELECT status,COUNT(*) AS n FROM attendance WHERE lesson_id=? GROUP BY status", (lid,))
        result = {r["status"]: r["n"] for r in rows}
        total = self.ctx.db.one("SELECT COUNT(*) AS n FROM lesson_seats WHERE lesson_id=? AND student_id IS NOT NULL", (lid,))["n"]
        return {"expected": total, "present": sum(result.get(k, 0) for k in ("已签到", "迟到")), "unsigned": max(0, total - sum(result.get(k, 0) for k in ("已签到", "迟到", "请假"))), **result}

    def lesson_detail_by_id(self, lid, include_command=False):
        lesson = self.ctx.db.one("SELECT l.*,c.name AS class_name FROM lessons l JOIN classes c ON c.id=l.class_id WHERE l.id=?", (lid,))
        if not lesson:
            raise ApiError("课次不存在", 404)
        seats = self.ctx.db.query("SELECT s.*,s.row_no,s.col_no FROM lesson_seats ls JOIN seats s ON s.id=ls.seat_id WHERE ls.lesson_id=? ORDER BY s.row_no,s.col_no", (lid,)) if False else self.ctx.db.query("SELECT ls.*,s.row_no,s.col_no FROM lesson_seats ls JOIN seats s ON s.id=ls.seat_id WHERE ls.lesson_id=? ORDER BY s.row_no,s.col_no", (lid,))
        att = {a["student_id"]: a for a in self.ctx.db.query("SELECT * FROM attendance WHERE lesson_id=?", (lid,))}
        assigned_students = set()
        for seat in seats:
            a = att.get(seat["student_id"]) if seat["student_id"] else None
            seat["attendance"] = a or {"status": "未签到"}
            if seat["student_id"]:
                assigned_students.add(seat["student_id"])
        # 无名单签到后加入课次的学生，按当前绑定补充显示
        extra = []
        for a in att.values():
            if a["student_id"] not in assigned_students and not any(s["student_id"] == a["student_id"] for s in seats):
                s = self.ctx.db.one("SELECT row_no,col_no FROM seats WHERE id=?", (a["seat_id"],)) if a["seat_id"] else None
                extra.append({"seat_id": a["seat_id"], "row_no": s["row_no"] if s else 0, "col_no": s["col_no"] if s else 0, "student_id": a["student_id"], "student_name": a["name"], "ip": None, "attendance": a})
        room = self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (lesson["room_id"],))
        import json
        room["corridors"], room["disabled"] = json.loads(room["corridors"]), json.loads(room["disabled"])
        if not include_command:
            lesson.pop("command", None)
        return {"lesson": lesson, "room": room, "seats": seats + extra, "stats": self.stats_for(lid)}

    def lesson_detail(self, req):
        return self.lesson_detail_by_id(int(req.params["id"]), True)

    def change_status(self, req):
        lid, status = int(req.params["id"]), req.json().get("status")
        if status not in ("签到中", "上课中", "已结束"):
            raise ApiError("课次状态不合法")
        end_at = now_iso() if status == "已结束" else None
        self.ctx.db.execute("UPDATE lessons SET status=?,end_at=COALESCE(?,end_at) WHERE id=?", (status, end_at, lid))
        if status == "已结束" and self.ctx.db.get_setting("active_lesson_id") == str(lid):
            self.ctx.db.execute("DELETE FROM settings WHERE key='active_lesson_id'")
        return self.lesson_detail_by_id(lid, True)

    def refresh_command(self, req):
        command = f"{random.randint(0,999999):06d}"
        self.ctx.db.execute("UPDATE lessons SET command=? WHERE id=?", (command, int(req.params["id"])))
        return {"command": command}

    def manual_attendance(self, req):
        lid, p = int(req.params["id"]), req.json()
        lesson = self.ctx.db.one("SELECT * FROM lessons WHERE id=?", (lid,))
        if not lesson:
            raise ApiError("课次不存在", 404)
        student_id = int(p.get("student_id", 0))
        status = p.get("status", "已签到")
        if status not in ("已签到", "未签到", "迟到", "请假"):
            raise ApiError("签到状态不合法")
        student = self.ctx.db.one("SELECT * FROM students WHERE id=?", (student_id,))
        if not student:
            raise ApiError("学生不存在")
        seat = self.ctx.db.one("SELECT seat_id FROM lesson_seats WHERE lesson_id=? AND student_id=?", (lid, student_id))
        with self.ctx.db.transaction() as con:
            if status == "未签到":
                con.execute("DELETE FROM attendance WHERE lesson_id=? AND student_id=?", (lid, student_id))
            else:
                con.execute("""INSERT INTO attendance(lesson_id,student_id,name,seat_id,status,checked_at,source) VALUES(?,?,?,?,?,?, 'teacher')
                    ON CONFLICT(lesson_id,student_id) DO UPDATE SET status=excluded.status,checked_at=excluded.checked_at,source='teacher'""", (lid, student_id, student["name"], seat[0] if seat else None, status, now_iso()))
        return self.lesson_detail_by_id(lid, True)

    def candidates(self, req):
        ctx = self.ctx.student_context(req.ip)
        if ctx["mode"] != "lesson":
            return []
        rows = self.ctx.db.query("""SELECT s.id,s.name FROM students s WHERE s.class_id=?
            AND NOT EXISTS (SELECT 1 FROM attendance a WHERE a.lesson_id=? AND a.student_id=s.id AND a.status IN ('已签到','迟到'))
            ORDER BY s.id""", (ctx["lesson"]["class_id"], ctx["lesson"]["id"]))
        return rows

    def checkin(self, req):
        p = req.json()
        context = self.ctx.student_context(req.ip)
        if context["mode"] == "trial":
            raise ApiError("当前处于座位核对模式，请结束核对后再签到", 409)
        if context["mode"] != "lesson" or context["lesson"]["status"] != "签到中":
            raise ApiError("当前未开放签到")
        if not context.get("seat"):
            raise ApiError("未识别到您电脑的 IP 对应座位，请联系老师检查 IP 排布", 403)
        lesson = self.ctx.db.one("SELECT * FROM lessons WHERE id=?", (context["lesson"]["id"],))
        command = str(p.get("command", "")).strip()
        if command != lesson["command"]:
            self.ctx.audit(f"ip:{req.ip}", "attendance.bad_command", lesson["id"], req.ip)
            raise ApiError("签到口令不正确", 403, "BAD_COMMAND")
        class_id, seat_id = lesson["class_id"], context["seat"]["id"]
        name = str(p.get("name", "")).strip()
        bound = context.get("student")
        try:
            with self.ctx.db.transaction() as con:
                if bound:
                    student_id, student_name = bound["id"], bound["name"]
                else:
                    if not name:
                        raise ApiError("未绑定座位时需要填写姓名")
                    found = con.execute("SELECT id,name FROM students WHERE class_id=? AND name=?", (class_id, name)).fetchone()
                    if found:
                        student_id, student_name = found["id"], found["name"]
                    else:
                        student_id = con.execute("INSERT INTO students(class_id,name,created_at) VALUES(?,?,?)", (class_id, name, now_iso())).lastrowid
                        student_name = name
                    target_student = con.execute("SELECT student_id FROM seat_assignments WHERE class_id=? AND seat_id=?", (class_id, seat_id)).fetchone()
                    old_seat = con.execute("SELECT seat_id FROM seat_assignments WHERE class_id=? AND student_id=?", (class_id, student_id)).fetchone()
                    if target_student and target_student[0] != student_id:
                        raise ApiError("该座位已绑定其他学生，请老师在教师端调整", 409)
                    if old_seat and old_seat[0] != seat_id:
                        # 已有固定座位的学生应从自己的座位签到，避免认错座位
                        raise ApiError("您的姓名已绑定其他座位，请老师核对；教师可在待选库中重新调座", 409)
                    if not old_seat:
                        con.execute("INSERT INTO seat_assignments(class_id,seat_id,student_id) VALUES(?,?,?)", (class_id, seat_id, student_id))
                    con.execute("INSERT INTO lesson_seats(lesson_id,seat_id,student_id,student_name,ip) VALUES(?,?,?,?,?) ON CONFLICT(lesson_id,seat_id) DO UPDATE SET student_id=excluded.student_id,student_name=excluded.student_name,ip=excluded.ip", (lesson["id"], seat_id, student_id, student_name, req.ip))
                start = datetime.strptime(lesson["start_at"], "%Y-%m-%d %H:%M:%S")
                status = "迟到" if datetime.now() > start + timedelta(minutes=lesson["late_after_minutes"]) else "已签到"
                con.execute("""INSERT INTO attendance(lesson_id,student_id,name,seat_id,status,checked_at,source) VALUES(?,?,?,?,?,?, 'student')
                    ON CONFLICT(lesson_id,student_id) DO UPDATE SET seat_id=excluded.seat_id,checked_at=excluded.checked_at""", (lesson["id"], student_id, student_name, seat_id, status, now_iso()))
        except sqlite3.IntegrityError:
            raise ApiError("座位或学生已被其他同学占用，请刷新后重试", 409)
        self.ctx.events.emit("attendance.completed", {"lesson_id": lesson["id"], "student_id": student_id, "status": status})
        return {"status": status, "name": student_name, "seat_label": context["seat_label"]}

    def export_attendance(self, req):
        lid = int(req.params["id"])
        detail = self.lesson_detail_by_id(lid, False)
        rows = [["座位", "IP", "姓名", "签到状态", "签到时间", "来源"]]
        for s in detail["seats"]:
            a = s["attendance"]
            rows.append([f"第{s['row_no']}行第{s['col_no']}列", s.get("ip") or "", s.get("student_name") or s["attendance"].get("name") or "", a["status"], a.get("checked_at") or "", a.get("source") or ""])
        return Response.file(to_xlsx(rows, "签到统计"), f"{detail['lesson']['title']}_签到统计.xlsx")
