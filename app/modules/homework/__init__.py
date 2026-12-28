import json
import sqlite3
from datetime import datetime
from pathlib import Path


def fmt_dt(value):
    if not value:
        return None
    s = str(value).strip().replace("T", " ")[:19]
    return s + ":00" if len(s) == 16 else s

from ...core.db import now_iso
from ...core.excel import to_xlsx
from ...core.files import clean_filename, ext_of, safe_child, save_bytes
from ...core.http import ApiError, Response


def as_bool(v, default=False):
    if v is None:
        return default
    if isinstance(v, str):
        return v.lower() in ("1", "true", "yes", "on")
    return bool(v)


class HomeworkModule:
    name = "homework"
    version = "1.0.0"

    def register(self, ctx):
        self.ctx = ctx
        r = ctx.router
        r.add("GET", "/api/v1/teacher/homework", self.teacher_list, "teacher")
        r.add("POST", "/api/v1/teacher/homework", self.teacher_create, "teacher")
        r.add("GET", "/api/v1/teacher/homework/:id", self.teacher_detail, "teacher")
        r.add("POST", "/api/v1/teacher/homework/:id/quota", self.update_quota, "teacher")
        r.add("POST", "/api/v1/teacher/submissions/:id/review", self.review, "teacher")
        r.add("GET", "/api/v1/teacher/homework/:id/export", self.export_scores, "teacher")
        r.add("GET", "/api/v1/files/homework/:id", self.download, "public")
        r.add("GET", "/api/v1/student/homework", self.student_list, "public")
        r.add("GET", "/api/v1/student/homework/:id", self.student_detail, "public")
        r.add("POST", "/api/v1/student/homework/:id/read", self.mark_read, "public")
        r.add("POST", "/api/v1/student/homework/:id/submit", self.student_submit, "public")

    def homework_row(self, hid):
        row = self.ctx.db.one("SELECT h.*,c.name AS class_name FROM homeworks h JOIN classes c ON c.id=h.class_id WHERE h.id=?", (hid,))
        if not row:
            raise ApiError("作业不存在", 404)
        row["allowed_exts"] = json.loads(row["allowed_exts"])
        row["attachments"] = self.ctx.db.query("SELECT id,filename,size,created_at FROM homework_files WHERE homework_id=? ORDER BY id", (hid,))
        return row

    def normalize_exts(self, value):
        if isinstance(value, str):
            value = [x.strip() for x in value.replace("，", ",").replace(" ", ",").split(",") if x.strip()]
        return [x.lower() if x.startswith(".") else "." + x.lower() for x in (value or [])]

    def teacher_create(self, req):
        p = req.json_or_form()
        cid, title = int(p.get("class_id", 0)), str(p.get("title", "")).strip()
        if not title or not self.ctx.db.one("SELECT id FROM classes WHERE id=?", (cid,)):
            raise ApiError("作业标题和发布班级不能为空")
        now = now_iso()
        start_at = fmt_dt(p.get("start_at")) or now
        due_at = fmt_dt(p.get("due_at")) or None
        exts = self.normalize_exts(p.get("allowed_exts"))
        vals = (title, p.get("description", ""), cid, start_at, due_at, int(as_bool(p.get("allow_late"), True)), int(as_bool(p.get("allow_repeat"), True)), int(as_bool(p.get("require_file"), True)), json.dumps(exts), int(p.get("max_file_mb", 100)), int(p.get("max_per_upload", 3)), int(p.get("max_total_files", 5)), int(p.get("min_interval_sec", 30)), now)
        if vals[9] < 1 or vals[10] < 1 or vals[11] < 1 or vals[12] < 0:
            raise ApiError("作业文件风控参数必须为正数（最小间隔可为 0）")
        hid = self.ctx.db.execute("""INSERT INTO homeworks(title,description,class_id,start_at,due_at,allow_late,allow_repeat,require_file,allowed_exts,max_file_mb,max_per_upload,max_total_files,min_interval_sec,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", vals)
        for f in req.files() if req.headers.get("Content-Type", "").startswith("multipart/") else []:
            data = f["data"]
            self.check_file_data(f["filename"], data, exts, vals[8], int(p.get("max_file_mb", 100)))
            stored, sha, size = save_bytes(self.ctx.config.upload_dir, f"hw_{hid}_att", f["filename"], data)
            self.ctx.db.execute("INSERT INTO homework_files(homework_id,filename,stored_name,size,sha256,created_at) VALUES(?,?,?,?,?,?)", (hid, clean_filename(f["filename"]), stored, size, sha, now_iso()))
        self.ctx.events.emit("homework.published", {"homework_id": hid, "class_id": cid})
        self.ctx.audit("teacher", "homework.create", title, req.ip)
        return self.homework_row(hid)

    @staticmethod
    def check_file_data(filename, data, exts, max_per_upload, max_mb):
        ext = ext_of(filename)
        if exts and ext not in exts:
            raise ApiError(f"文件 {clean_filename(filename)} 格式 {ext or '无后缀'} 不符合限制")
        if len(data) > int(max_mb) * 1024 * 1024:
            raise ApiError(f"文件 {clean_filename(filename)} 超过单文件 {max_mb}MB 限制", 413)
        if len(data) == 0:
            raise ApiError(f"文件 {clean_filename(filename)} 内容为空")

    def teacher_list(self, req):
        rows = self.ctx.db.query("SELECT h.*,c.name AS class_name FROM homeworks h JOIN classes c ON c.id=h.class_id ORDER BY h.id DESC")
        for r in rows:
            r["allowed_exts"] = json.loads(r["allowed_exts"])
            r["submitted_students"] = self.ctx.db.one("SELECT COUNT(DISTINCT student_id) AS n FROM submissions WHERE homework_id=?", (r["id"],))["n"]
        return rows

    def teacher_detail(self, req):
        hid = int(req.params["id"])
        hw = self.homework_row(hid)
        students = self.ctx.db.query("SELECT id,name FROM students WHERE class_id=? ORDER BY id", (hw["class_id"],))
        items = []
        for s in students:
            subs = self.ctx.db.query("SELECT * FROM submissions WHERE homework_id=? AND student_id=? ORDER BY version DESC", (hid, s["id"]))
            for sub in subs:
                sub["files"] = self.ctx.db.query("SELECT id,filename,size,created_at FROM submission_files WHERE submission_id=? ORDER BY id", (sub["id"],))
            quota = self.ctx.db.one("SELECT * FROM student_quotas WHERE homework_id=? AND student_id=?", (hid, s["id"])) or {"extra_files": 0, "extra_submissions": 0, "reset_interval_at": None}
            used_files = self.ctx.db.one("SELECT COUNT(*) AS n FROM submission_files WHERE homework_id=? AND student_id=?", (hid, s["id"]))["n"]
            items.append({"student": s, "submissions": subs, "latest": subs[0] if subs else None, "used_files": used_files, "quota": quota})
        return {"homework": hw, "students": items}

    def require_student(self, req, homework=None):
        ctx = self.ctx.student_context(req.ip)
        if ctx["mode"] != "lesson" or not ctx.get("student"):
            raise ApiError("请先按当前班级完成座位绑定或签到", 403, "STUDENT_UNBOUND")
        if homework and ctx["lesson"]["class_id"] != homework["class_id"]:
            raise ApiError("该作业不属于当前上课班级", 403)
        return ctx, ctx["student"]

    def student_list(self, req):
        ctx = self.ctx.student_context(req.ip)
        if ctx["mode"] != "lesson":
            return {"unread": 0, "items": [], "student": None}
        cid = ctx["lesson"]["class_id"]
        sid = ctx["student"]["id"] if ctx.get("student") else None
        rows = self.ctx.db.query("SELECT * FROM homeworks WHERE class_id=? ORDER BY id DESC LIMIT 100", (cid,))
        items = []
        for r in rows:
            subs = self.ctx.db.query("SELECT id,version,status,score,comment,created_at FROM submissions WHERE homework_id=? AND student_id=? ORDER BY version DESC", (r["id"], sid)) if sid else []
            read = self.ctx.db.one("SELECT read_at FROM homework_reads WHERE homework_id=? AND student_id=?", (r["id"], sid)) if sid else None
            items.append({"id": r["id"], "title": r["title"], "due_at": r["due_at"], "class_id": r["class_id"], "unread": bool(sid and not read), "latest_submission": subs[0] if subs else None})
        return {"unread": sum(1 for x in items if x["unread"]), "items": items, "student": ctx.get("student")}

    def student_detail(self, req):
        hid = int(req.params["id"])
        hw = self.homework_row(hid)
        ctx, student = self.require_student(req, hw)
        subs = self.ctx.db.query("SELECT * FROM submissions WHERE homework_id=? AND student_id=? ORDER BY version DESC", (hid, student["id"]))
        for s in subs:
            s["files"] = self.ctx.db.query("SELECT id,filename,size,created_at FROM submission_files WHERE submission_id=? ORDER BY id", (s["id"],))
        quota = self.ctx.db.one("SELECT * FROM student_quotas WHERE homework_id=? AND student_id=?", (hid, student["id"])) or {"extra_files": 0, "extra_submissions": 0}
        used_files = self.ctx.db.one("SELECT COUNT(*) AS n FROM submission_files WHERE homework_id=? AND student_id=?", (hid, student["id"]))["n"]
        return {"homework": hw, "submissions": subs, "usage": {"used_files": used_files, "file_limit": hw["max_total_files"] + quota["extra_files"], "used_submissions": len(subs), "submission_limit": (10**9 if hw["allow_repeat"] else 1) + quota["extra_submissions"], "extra_files": quota["extra_files"]}}

    def mark_read(self, req):
        _, student = self.require_student(req)
        self.ctx.db.execute("INSERT INTO homework_reads(homework_id,student_id,read_at) VALUES(?,?,?) ON CONFLICT(homework_id,student_id) DO UPDATE SET read_at=excluded.read_at", (int(req.params["id"]), student["id"], now_iso()))
        return {"read": True}

    def student_submit(self, req):
        hid = int(req.params["id"])
        hw = self.homework_row(hid)
        _, student = self.require_student(req, hw)
        now_dt, now = datetime.now(), now_iso()
        if hw["start_at"] and now_dt < datetime.strptime(hw["start_at"], "%Y-%m-%d %H:%M:%S"):
            raise ApiError("作业尚未开始")
        is_late = bool(hw["due_at"] and now_dt > datetime.strptime(hw["due_at"], "%Y-%m-%d %H:%M:%S"))
        if is_late and not hw["allow_late"]:
            raise ApiError("作业已截止且不允许迟交")
        files = req.files()
        remark = req.form().get("remark", "")
        if hw["require_file"] and not files:
            raise ApiError("本作业要求至少上传一个文件")
        if len(files) > hw["max_per_upload"]:
            raise ApiError(f"单次最多上传 {hw['max_per_upload']} 个文件")
        for f in files:
            self.check_file_data(f["filename"], f["data"], hw["allowed_exts"], hw["max_per_upload"], hw["max_file_mb"])
        saved = []
        try:
            with self.ctx.db.transaction() as con:
                subs = [dict(x) for x in con.execute("SELECT * FROM submissions WHERE homework_id=? AND student_id=? ORDER BY version DESC", (hid, student["id"])).fetchall()]
                quota = con.execute("SELECT * FROM student_quotas WHERE homework_id=? AND student_id=?", (hid, student["id"])).fetchone()
                extra_files = quota["extra_files"] if quota else 0
                extra_subs = quota["extra_submissions"] if quota else 0
                if not hw["allow_repeat"] and len(subs) >= 1 + extra_subs:
                    raise ApiError("本作业不允许重复提交，如需补交请联系教师增加次数", 429)
                used = con.execute("SELECT COUNT(*) AS n FROM submission_files WHERE homework_id=? AND student_id=?", (hid, student["id"])).fetchone()["n"]
                if used + len(files) > hw["max_total_files"] + extra_files:
                    raise ApiError(f"累计文件额度不足：已用 {used} 个，最多允许 {hw['max_total_files'] + extra_files} 个；如需增加请联系教师", 429)
                interval_reset = quota["reset_interval_at"] if quota else None
                relevant = [s for s in subs if not interval_reset or s["created_at"] > interval_reset]
                if relevant and hw["min_interval_sec"] > 0:
                    last = datetime.strptime(relevant[0]["created_at"], "%Y-%m-%d %H:%M:%S")
                    remain = int((hw["min_interval_sec"] - (now_dt - last).total_seconds()) + 0.999)
                    if remain > 0:
                        raise ApiError(f"提交过于频繁，请 {max(1, remain)} 秒后重试", 429, "RATE_LIMITED")
                version = (subs[0]["version"] + 1) if subs else 1
                status = "迟交" if is_late else "已提交"
                sid = con.execute("INSERT INTO submissions(homework_id,student_id,version,status,comment,created_at) VALUES(?,?,?,?,?,?)", (hid, student["id"], version, status, str(remark)[:500], now)).lastrowid
                for f in files:
                    stored, sha, size = save_bytes(self.ctx.config.upload_dir, f"hw_{hid}_sub", f["filename"], f["data"])
                    saved.append(stored)
                    con.execute("INSERT INTO submission_files(submission_id,homework_id,student_id,filename,stored_name,size,sha256,created_at) VALUES(?,?,?,?,?,?,?,?)", (sid, hid, student["id"], clean_filename(f["filename"]), stored, size, sha, now))
        except Exception:
            for name in saved:
                try:
                    safe_child(Path(self.ctx.config.upload_dir) / f"hw_{hid}_sub", name).unlink(missing_ok=True)
                except Exception:
                    pass
            raise
        self.ctx.events.emit("homework.submitted", {"homework_id": hid, "student_id": student["id"], "version": version})
        return {"submitted": True, "version": version, "status": status}

    def update_quota(self, req):
        hid = int(req.params["id"])
        hw = self.homework_row(hid)
        p = req.json()
        sid = int(p.get("student_id", 0))
        student = self.ctx.db.one("SELECT id FROM students WHERE id=? AND class_id=?", (sid, hw["class_id"]))
        if not student:
            raise ApiError("学生不属于该作业班级")
        extra_files = max(0, int(p.get("extra_files", 0)))
        extra_subs = max(0, int(p.get("extra_submissions", 0)))
        reset_interval = now_iso() if p.get("reset_interval") else None
        self.ctx.db.execute("""INSERT INTO student_quotas(homework_id,student_id,extra_files,extra_submissions,reset_interval_at) VALUES(?,?,?,?,?)
            ON CONFLICT(homework_id,student_id) DO UPDATE SET extra_files=excluded.extra_files,extra_submissions=excluded.extra_submissions,reset_interval_at=COALESCE(excluded.reset_interval_at,student_quotas.reset_interval_at)""", (hid, sid, extra_files, extra_subs, reset_interval))
        return {"saved": True}

    def review(self, req):
        sid, p = int(req.params["id"]), req.json()
        sub = self.ctx.db.one("SELECT * FROM submissions WHERE id=?", (sid,))
        if not sub:
            raise ApiError("提交记录不存在", 404)
        score = p.get("score")
        if score is not None:
            score = float(score)
            if score < 0 or score > 100:
                raise ApiError("分数须在 0-100 之间")
        status = "已退回" if p.get("returned") else "已批改"
        self.ctx.db.execute("UPDATE submissions SET status=?,score=?,comment=?,reviewed_at=? WHERE id=?", (status, score, str(p.get("comment", ""))[:1000], now_iso(), sid))
        if p.get("returned") and p.get("grant_extra_submission", True):
            self.ctx.db.execute("""INSERT INTO student_quotas(homework_id,student_id,extra_submissions) VALUES(?,?,1)
                ON CONFLICT(homework_id,student_id) DO UPDATE SET extra_submissions=student_quotas.extra_submissions+1""", (sub["homework_id"], sub["student_id"]))
        return {"reviewed": True, "status": status}

    def export_scores(self, req):
        hid = int(req.params["id"])
        data = self.teacher_detail_data(hid)
        rows = [["班级", "姓名", "已用文件数", "最新版本", "状态", "分数", "评语", "提交时间"]]
        for item in data["students"]:
            latest = item["latest"] or {}
            rows.append([data["homework"]["class_name"], item["student"]["name"], item["used_files"], latest.get("version", ""), latest.get("status", "未交"), latest.get("score", ""), latest.get("comment", ""), latest.get("created_at", "")])
        return Response.file(to_xlsx(rows, "作业成绩"), f"{data['homework']['title']}_成绩.xlsx")

    def teacher_detail_data(self, hid):
        hw = self.homework_row(hid)
        students = self.ctx.db.query("SELECT id,name FROM students WHERE class_id=? ORDER BY id", (hw["class_id"],))
        items = []
        for s in students:
            subs = self.ctx.db.query("SELECT * FROM submissions WHERE homework_id=? AND student_id=? ORDER BY version DESC", (hid, s["id"]))
            used = self.ctx.db.one("SELECT COUNT(*) AS n FROM submission_files WHERE homework_id=? AND student_id=?", (hid, s["id"]))["n"]
            items.append({"student": s, "latest": subs[0] if subs else None, "used_files": used})
        return {"homework": hw, "students": items}

    def download(self, req):
        fid = int(req.params["id"])
        kind = req.query.get("kind", "attachment")
        if kind == "attachment":
            row = self.ctx.db.one("SELECT f.*,h.class_id FROM homework_files f JOIN homeworks h ON h.id=f.homework_id WHERE f.id=?", (fid,))
            category = None
            filename = row["filename"] if row else ""
            directory = self.ctx.config.upload_dir / (f"hw_{row['homework_id']}_att") if row else self.ctx.config.upload_dir
            owner_student = None
        else:
            row = self.ctx.db.one("""SELECT f.*,s.version,h.title AS homework_title,h.class_id,c.name AS class_name,st.name AS student_name
                FROM submission_files f JOIN submissions s ON s.id=f.submission_id JOIN homeworks h ON h.id=f.homework_id
                JOIN classes c ON c.id=h.class_id JOIN students st ON st.id=f.student_id WHERE f.id=?""", (fid,))
            directory = self.ctx.config.upload_dir / (f"hw_{row['homework_id']}_sub") if row else self.ctx.config.upload_dir
            filename = f"{row['class_name']}_{row['student_name']}_{row['homework_title']}_V{row['version']}_{row['filename']}" if row else ""
            owner_student = row["student_id"] if row else None
        if not row:
            raise ApiError("文件不存在", 404)
        if req.ctx and req.ctx.get("role") == "teacher":
            pass
        else:
            hw = self.homework_row(row["homework_id"])
            _, student = self.require_student(req, hw)
            if owner_student is not None and student["id"] != owner_student:
                raise ApiError("无权下载其他同学的作业文件", 403)
        path = safe_child(directory, row["stored_name"])
        if not path.exists():
            raise ApiError("服务器上的文件已丢失", 404)
        return Response.file(path.read_bytes(), filename)
