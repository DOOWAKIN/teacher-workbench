import sqlite3
from datetime import datetime

from ...core.db import now_iso
from ...core.excel import read_table, to_xlsx
from ...core.http import ApiError, Response


class ClassesModule:
    name = "classes"
    version = "1.0.0"

    def register(self, ctx):
        self.ctx = ctx
        r = ctx.router
        r.add("GET", "/api/v1/teacher/classes", self.list_classes, "teacher")
        r.add("POST", "/api/v1/teacher/classes", self.create_class, "teacher")
        r.add("POST", "/api/v1/teacher/classes/:id/import", self.import_students, "teacher")
        r.add("GET", "/api/v1/teacher/classes/:id/students", self.list_students, "teacher")
        r.add("POST", "/api/v1/teacher/classes/:id/students", self.add_student, "teacher")
        r.add("DELETE", "/api/v1/teacher/students/:id", self.delete_student, "teacher")
        r.add("GET", "/api/v1/teacher/classes/:id/export", self.export_students, "teacher")
        r.add("GET", "/api/v1/teacher/templates/students.xlsx", self.template, "teacher")
        ctx.events.on("attendance.completed", lambda p: ctx.audit("event", "student.checked_in", p))

    def list_classes(self, req):
        return self.ctx.db.query("""SELECT c.*, COUNT(s.id) AS student_count,
            (SELECT COUNT(*) FROM seat_assignments a WHERE a.class_id=c.id) AS assigned_count
            FROM classes c LEFT JOIN students s ON s.class_id=c.id GROUP BY c.id ORDER BY c.id""")

    def create_class(self, req):
        name = str(req.json().get("name", "")).strip()
        if not name:
            raise ApiError("班级名称不能为空")
        try:
            cid = self.ctx.db.execute("INSERT INTO classes(name,created_at) VALUES(?,?)", (name, now_iso()))
        except sqlite3.IntegrityError:
            raise ApiError("班级名称已存在", 409)
        self.ctx.audit("teacher", "class.create", name, req.ip)
        return self.ctx.db.one("SELECT * FROM classes WHERE id=?", (cid,))

    def import_students(self, req):
        cid = int(req.params["id"])
        if not self.ctx.db.one("SELECT id FROM classes WHERE id=?", (cid,)):
            raise ApiError("班级不存在", 404)
        files = req.files()
        if not files:
            raise ApiError("请选择 .xlsx 或 .csv 名单文件")
        try:
            rows = read_table(files[0]["filename"], files[0]["data"])
        except ValueError as exc:
            raise ApiError(str(exc))
        start = 1 if rows and any(str(x).strip() in ("姓名", "班级", "name") for x in rows[0][:2]) else 0
        added, skipped, errors = 0, 0, []
        with self.ctx.db.transaction() as con:
            for index, row in enumerate(rows[start:], start + 1):
                values = [str(x).strip() for x in row]
                if not values or not values[0]:
                    continue
                if len(values) >= 2 and values[0] and values[1]:
                    cls_name, student_name = values[0], values[1]
                    if cls_name not in (self.ctx.db.one("SELECT name FROM classes WHERE id=?", (cid,))["name"],):
                        target = con.execute("SELECT id FROM classes WHERE name=?", (cls_name,)).fetchone()
                        target_cid = target[0] if target else None
                        if target_cid is None:
                            errors.append(f"第{index}行：班级“{cls_name}”尚未创建")
                            continue
                    else:
                        target_cid = cid
                else:
                    target_cid, student_name = cid, values[0]
                try:
                    con.execute("INSERT INTO students(class_id,name,created_at) VALUES(?,?,?)", (target_cid, student_name, now_iso()))
                    added += 1
                except sqlite3.IntegrityError:
                    skipped += 1
        self.ctx.audit("teacher", "students.import", f"class={cid},added={added},skipped={skipped}", req.ip)
        return {"added": added, "skipped": skipped, "errors": errors}

    def list_students(self, req):
        return self.ctx.db.query("SELECT * FROM students WHERE class_id=? ORDER BY id", (int(req.params["id"]),))

    def add_student(self, req):
        cid, name = int(req.params["id"]), str(req.json().get("name", "")).strip()
        if not name:
            raise ApiError("姓名不能为空")
        try:
            sid = self.ctx.db.execute("INSERT INTO students(class_id,name,created_at) VALUES(?,?,?)", (cid, name, now_iso()))
        except sqlite3.IntegrityError:
            raise ApiError("该班级已存在同名学生", 409)
        return self.ctx.db.one("SELECT * FROM students WHERE id=?", (sid,))

    def delete_student(self, req):
        sid = int(req.params["id"])
        with self.ctx.db.transaction() as con:
            con.execute("DELETE FROM seat_assignments WHERE student_id=?", (sid,))
            try:
                con.execute("DELETE FROM students WHERE id=?", (sid,))
            except sqlite3.IntegrityError:
                raise ApiError("学生已有作业、答卷或历史记录，不能删除；可保留历史数据并停止其座位绑定", 409)
        return {"deleted": True}

    def export_students(self, req):
        cid = int(req.params["id"])
        cls = self.ctx.db.one("SELECT name FROM classes WHERE id=?", (cid,))
        rows = [["班级", "姓名"]] + [[cls["name"], r["name"]] for r in self.ctx.db.query("SELECT name FROM students WHERE class_id=? ORDER BY id", (cid,))]
        return Response.file(to_xlsx(rows, "学生名单"), f"{cls['name']}_学生名单.xlsx")

    def template(self, req):
        return Response.file(to_xlsx([["班级", "姓名"], ["七年级一班", "张三"], ["七年级一班", "李四"]], "学生导入模板"), "学生名单导入模板.xlsx")
