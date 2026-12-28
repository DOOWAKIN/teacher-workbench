import json
import sqlite3

from ...core.db import now_iso
from ...core.http import ApiError


class SeatingModule:
    name = "seating"
    version = "1.1.0"

    def register(self, ctx):
        self.ctx = ctx
        r = ctx.router
        r.add("GET", "/api/v1/teacher/rooms", self.list_rooms, "teacher")
        r.add("POST", "/api/v1/teacher/rooms", self.create_room, "teacher")
        r.add("GET", "/api/v1/teacher/rooms/:id/seats", self.room_seats, "teacher")
        r.add("PUT", "/api/v1/teacher/rooms/:id", self.update_room, "teacher")
        r.add("GET", "/api/v1/teacher/seating", self.seating_view, "teacher")
        r.add("POST", "/api/v1/teacher/seating/auto", self.auto_assign, "teacher")
        r.add("POST", "/api/v1/teacher/seating/assign", self.assign, "teacher")
        r.add("POST", "/api/v1/teacher/seating/unassign", self.unassign, "teacher")
        r.add("POST", "/api/v1/teacher/ip-plans/preview", self.preview_plan, "teacher")
        r.add("GET", "/api/v1/teacher/ip-plans", self.list_plans, "teacher")
        r.add("POST", "/api/v1/teacher/ip-plans", self.create_plan, "teacher")
        r.add("GET", "/api/v1/teacher/ip-plans/:id", self.get_plan, "teacher")
        r.add("POST", "/api/v1/teacher/ip-plans/:id/trial", self.trial_plan, "teacher")
        r.add("POST", "/api/v1/teacher/ip-plans/:id/activate", self.activate_plan, "teacher")
        r.add("POST", "/api/v1/teacher/ip-plans/stop-trial", self.stop_trial, "teacher")
        r.add("GET", "/api/v1/student/seat-check", self.student_seat_check, "public")
        r.add("GET", "/api/v1/student/context", self.student_context, "public")

    def create_room(self, req):
        p = req.json()
        name, rows, cols = str(p.get("name", "")).strip(), int(p.get("rows", 0)), int(p.get("cols", 0))
        if not name or not (1 <= rows <= 30) or not (1 <= cols <= 30):
            raise ApiError("教室名称不能为空，行列范围须为 1-30")
        corridors = self.normalize_corridors(p.get("corridors", []), cols)
        disabled = self.normalize_cells(p.get("disabled", []), rows, cols)
        podium_position = p.get("podium_position", "top")
        if podium_position not in ("top", "bottom"):
            raise ApiError("讲台位置仅支持 top（上方）或 bottom（下方）")
        try:
            rid = self.ctx.db.execute("INSERT INTO rooms(name,rows,cols,corridors,disabled,podium_position,created_at) VALUES(?,?,?,?,?,?,?)", (name, rows, cols, json.dumps(corridors), json.dumps(disabled), podium_position, now_iso()))
        except sqlite3.IntegrityError:
            raise ApiError("教室名称已存在", 409)
        with self.ctx.db.transaction() as con:
            for r in range(1, rows + 1):
                for c in range(1, cols + 1):
                    con.execute("INSERT INTO seats(room_id,row_no,col_no) VALUES(?,?,?)", (rid, r, c))
        return self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (rid,))

    @staticmethod
    def normalize_corridors(values, cols):
        if isinstance(values, str):
            values = [v.strip() for v in values.replace("，", ",").split(",") if v.strip()]
        result = sorted(set(int(v) for v in values))
        if any(v < 1 or v >= cols for v in result):
            raise ApiError(f"走廊位置应填写第几列之后，范围 1-{cols-1}")
        return result

    @staticmethod
    def normalize_cells(values, rows, cols):
        result = []
        for item in values:
            if isinstance(item, str):
                parts = item.replace(":", ",").split(",")
                item = (int(parts[0]), int(parts[1]))
            r, c = int(item[0]), int(item[1])
            if not (1 <= r <= rows and 1 <= c <= cols):
                raise ApiError("空座位坐标超出教室范围")
            result.append(f"{r},{c}")
        return sorted(set(result))

    def room_seats(self, req):
        return self.ctx.db.query("SELECT * FROM seats WHERE room_id=? ORDER BY row_no,col_no", (int(req.params["id"]),))

    def update_room(self, req):
        rid, p = int(req.params["id"]), req.json()
        room = self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (rid,))
        if not room:
            raise ApiError("教室不存在", 404)
        corridors = self.normalize_corridors(p.get("corridors", json.loads(room["corridors"])), room["cols"])
        disabled = self.normalize_cells(p.get("disabled", json.loads(room["disabled"])), room["rows"], room["cols"])
        podium_position = p.get("podium_position", room.get("podium_position", "top"))
        if podium_position not in ("top", "bottom"):
            raise ApiError("讲台位置仅支持 top（上方）或 bottom（下方）")
        self.ctx.db.execute("UPDATE rooms SET name=?,corridors=?,disabled=?,podium_position=? WHERE id=?", (p.get("name", room["name"]), json.dumps(corridors), json.dumps(disabled), podium_position, rid))
        return self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (rid,))

    def list_rooms(self, req):
        return [dict(r, corridors=json.loads(r["corridors"]), disabled=json.loads(r["disabled"]), active_plan_id=self.ctx.db.get_setting(f"room_{r['id']}_active_plan")) for r in self.ctx.db.query("SELECT * FROM rooms ORDER BY id")]

    def seating_view(self, req):
        class_id, room_id = int(req.query.get("class_id", 0)), int(req.query.get("room_id", 0))
        room = self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (room_id,))
        if not room:
            raise ApiError("教室不存在", 404)
        students = self.ctx.db.query("SELECT * FROM students WHERE class_id=? ORDER BY id", (class_id,))
        assigns = self.ctx.db.query("""SELECT a.*, st.name AS student_name, s.row_no, s.col_no FROM seat_assignments a
            JOIN students st ON st.id=a.student_id JOIN seats s ON s.id=a.seat_id WHERE a.class_id=? AND s.room_id=?""", (class_id, room_id))
        bound = {a["student_id"] for a in assigns}
        room["corridors"], room["disabled"] = json.loads(room["corridors"]), json.loads(room["disabled"])
        return {"room": room, "assignments": assigns, "pending_students": [s for s in students if s["id"] not in bound], "students": students}

    def auto_assign(self, req):
        p = req.json()
        class_id, room_id = int(p.get("class_id", 0)), int(p.get("room_id", 0))
        room = self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (room_id,))
        if not room:
            raise ApiError("教室不存在", 404)
        assigned = self.ctx.db.query("""SELECT a.* FROM seat_assignments a JOIN seats s ON s.id=a.seat_id
            WHERE a.class_id=? AND s.room_id=?""", (class_id, room_id))
        occupied_seats, assigned_students = {x["seat_id"] for x in assigned}, {x["student_id"] for x in assigned}
        pending = [s["id"] for s in self.ctx.db.query("SELECT id FROM students WHERE class_id=? ORDER BY id", (class_id,)) if s["id"] not in assigned_students]
        disabled = self.ctx.disabled_set(room)
        seats = [s for s in self.ctx.db.query("SELECT id,row_no,col_no FROM seats WHERE room_id=? ORDER BY row_no,col_no", (room_id,)) if (s["row_no"], s["col_no"]) not in disabled and s["id"] not in occupied_seats]
        if len(pending) > len(seats):
            raise ApiError(f"剩余学生 {len(pending)} 人，空座位仅 {len(seats)} 个")
        with self.ctx.db.transaction() as con:
            for sid, seat in zip(pending, seats):
                # 一名学生在一个班级仍只保留一个固定座位；在新教室自动排座即转移到该教室。
                con.execute("DELETE FROM seat_assignments WHERE class_id=? AND student_id=?", (class_id, sid))
                con.execute("INSERT INTO seat_assignments(class_id,seat_id,student_id) VALUES(?,?,?)", (class_id, seat["id"], sid))
        self.ctx.events.emit("student.bound", {"class_id": class_id, "count": len(pending)})
        return {"assigned": len(pending)}

    def assign(self, req):
        p = req.json()
        class_id, student_id, seat_id = int(p.get("class_id", 0)), int(p.get("student_id", 0)), int(p.get("seat_id", 0))
        swap = bool(p.get("swap", True))
        student = self.ctx.db.one("SELECT id FROM students WHERE id=? AND class_id=?", (student_id, class_id))
        seat = self.ctx.db.one("SELECT * FROM seats WHERE id=?", (seat_id,))
        if not student or not seat:
            raise ApiError("学生或座位不存在", 404)
        room = self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (seat["room_id"],))
        if (seat["row_no"], seat["col_no"]) in self.ctx.disabled_set(room):
            raise ApiError("目标为空座位或禁用位置")
        try:
            with self.ctx.db.transaction() as con:
                old = con.execute("SELECT seat_id FROM seat_assignments WHERE class_id=? AND student_id=?", (class_id, student_id)).fetchone()
                target = con.execute("SELECT student_id FROM seat_assignments WHERE class_id=? AND seat_id=?", (class_id, seat_id)).fetchone()
                old_seat = old[0] if old else None
                target_student = target[0] if target else None
                if old_seat == seat_id:
                    return {"moved": False}
                con.execute("DELETE FROM seat_assignments WHERE class_id=? AND student_id=?", (class_id, student_id))
                if target_student:
                    if swap and old_seat:
                        con.execute("INSERT INTO seat_assignments(class_id,seat_id,student_id) VALUES(?,?,?)", (class_id, old_seat, target_student))
                    else:
                        con.execute("DELETE FROM seat_assignments WHERE class_id=? AND student_id=?", (class_id, target_student))
                con.execute("INSERT INTO seat_assignments(class_id,seat_id,student_id) VALUES(?,?,?)", (class_id, seat_id, student_id))
        except sqlite3.IntegrityError:
            raise ApiError("座位占用冲突，请刷新后重试", 409)
        self.ctx.events.emit("student.bound", {"class_id": class_id, "student_id": student_id, "seat_id": seat_id})
        return {"moved": True}

    def unassign(self, req):
        p = req.json()
        self.ctx.db.execute("DELETE FROM seat_assignments WHERE class_id=? AND student_id=?", (int(p.get("class_id", 0)), int(p.get("student_id", 0))))
        return {"unassigned": True}

    def _room_from(self, payload):
        room = self.ctx.db.one("SELECT * FROM rooms WHERE id=?", (int(payload.get("room_id", 0)),))
        if not room:
            raise ApiError("教室不存在", 404)
        return room

    def preview_plan(self, req):
        return {"mappings": self.ctx.build_ip_plan(req.json(), self._room_from(req.json()))}

    def create_plan(self, req):
        p = req.json()
        room = self._room_from(p)
        mappings = self.ctx.build_ip_plan(p, room)
        name = p.get("name") or f"{p.get('method','row')}-{now_iso()[5:16]}"
        pid = self.ctx.db.execute("INSERT INTO ip_plans(room_id,name,start_ip,end_ip,exclude_ips,method,start_corner,status,created_at) VALUES(?,?,?,?,?,?,?,'draft',?)", (room["id"], name, p["start_ip"].strip(), p["end_ip"].strip(), json.dumps(p.get("exclude_ips", []) if not isinstance(p.get("exclude_ips"), str) else [x.strip() for x in p["exclude_ips"].replace("，", ",").split(",") if x.strip()], ensure_ascii=False), p.get("method", "row"), p.get("start_corner", "top-left"), now_iso()))
        with self.ctx.db.transaction() as con:
            con.executemany("INSERT INTO ip_bindings(plan_id,ip,seat_id) VALUES(?,?,?)", [(m["ip"], m["seat_id"]) for m in mappings] and [(pid, m["ip"], m["seat_id"]) for m in mappings])
        return self.get_plan_data(pid)

    def get_plan_data(self, pid):
        plan = self.ctx.db.one("SELECT * FROM ip_plans WHERE id=?", (pid,))
        if not plan:
            raise ApiError("排布方案不存在", 404)
        plan["exclude_ips"] = json.loads(plan["exclude_ips"])
        plan["mappings"] = self.ctx.db.query("""SELECT b.ip,b.seat_id,s.row_no,s.col_no FROM ip_bindings b JOIN seats s ON s.id=b.seat_id WHERE b.plan_id=? ORDER BY s.row_no,s.col_no""", (pid,))
        plan["active"] = self.ctx.db.get_setting(f"room_{plan['room_id']}_active_plan") == str(pid)
        plan["trial"] = self.ctx.db.get_setting("trial_plan_id") == str(pid)
        return plan

    def list_plans(self, req):
        rows = self.ctx.db.query("SELECT id FROM ip_plans ORDER BY id DESC")
        return [self.get_plan_data(r["id"]) for r in rows]

    def get_plan(self, req):
        return self.get_plan_data(int(req.params["id"]))

    def trial_plan(self, req):
        pid = int(req.params["id"])
        self.get_plan_data(pid)
        self.ctx.db.set_setting("trial_plan_id", pid)
        return {"trial": True, "plan_id": pid}

    def stop_trial(self, req):
        self.ctx.db.execute("DELETE FROM settings WHERE key='trial_plan_id'")
        return {"trial": False}

    def activate_plan(self, req):
        pid = int(req.params["id"])
        plan = self.get_plan_data(pid)
        active = self.ctx.active_lesson()
        if active and active["room_id"] == plan["room_id"]:
            raise ApiError("当前教室已有进行中的课次，请先结束课次再应用正式 IP 排布", 409)
        self.ctx.db.set_setting(f"room_{plan['room_id']}_active_plan", pid)
        self.ctx.db.set_setting(f"plan_{plan['room_id']}_active", pid)
        self.ctx.db.execute("UPDATE ip_plans SET status='archived' WHERE room_id=? AND status='active'", (plan["room_id"],))
        self.ctx.db.execute("UPDATE ip_plans SET status='active' WHERE id=?", (pid,))
        self.ctx.db.execute("DELETE FROM settings WHERE key='trial_plan_id'")
        self.ctx.audit("teacher", "ip_plan.activate", pid, req.ip)
        return {"active_plan_id": pid}

    def student_seat_check(self, req):
        ctx = self.ctx.student_context(req.ip)
        return ctx

    def student_context(self, req):
        return self.ctx.student_context(req.ip)
