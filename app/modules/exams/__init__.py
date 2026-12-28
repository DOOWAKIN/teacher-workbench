import json
import random
import re
import unicodedata
from datetime import datetime, timedelta

from ...core.db import now_iso
from ...core.excel import read_table, to_xlsx
from ...core.http import ApiError, Response

TYPES = {"单选题", "判断题", "多选题", "填空题"}
TYPE_MAP = {"单选": "单选题", "单选题": "单选题", "选择": "单选题", "判断": "判断题", "判断题": "判断题", "多选": "多选题", "多选题": "多选题", "填空": "填空题", "填空题": "填空题"}


def fmt_dt(value):
    if not value:
        return ""
    return str(value).replace("T", " ")[:19]


def normalize_answer(value):
    text = unicodedata.normalize("NFKC", str(value)).strip().lower()
    return text


def canonical_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x).strip() for x in value]
    return [x.strip() for x in re.split(r"[,，、|;\s]+", str(value)) if x.strip()]


def grade_answer(qtype, answers, given):
    correct = answers if isinstance(answers, list) else json.loads(answers)
    given = given if isinstance(given, list) else (given.get("value", []) if isinstance(given, dict) else [])
    if not isinstance(given, list):
        given = [str(given)]
    given = [str(x) for x in given]
    if qtype in ("单选题", "判断题"):
        ok = len(given) == 1 and len(correct) >= 1 and given[0].strip() == str(correct[0]).strip()
        return 1 if ok else 0, 1 if given else 0, False
    if qtype == "多选题":
        ok = len(given) > 0 and set(given) == {str(x) for x in correct}
        return 1 if ok else 0, 1 if given else 0, False
    # 填空题：多个标准答案，忽略大小写和全半角；不明确的非空答案交人工复核
    normalized = [normalize_answer(x) for x in given if str(x).strip()]
    expected = {normalize_answer(x) for x in correct}
    if not normalized:
        return 0, 0, False
    if any(x in expected for x in normalized):
        return 1, 1, False
    return 0, 1, True


def parse_options(value, qtype):
    if qtype == "判断题":
        return [{"key": "A", "text": "正确"}, {"key": "B", "text": "错误"}]
    if isinstance(value, list):
        items = value
    else:
        items = [x for x in re.split(r"\||\n", str(value or "")) if x.strip()]
    result = []
    for i, item in enumerate(items):
        if isinstance(item, dict):
            result.append({"key": str(item.get("key") or chr(65 + i)), "text": str(item.get("text") or "")})
            continue
        text = str(item).strip()
        m = re.match(r"^([A-Za-z])[\.\、\)\s：:]+(.*)$", text)
        key = m.group(1).upper() if m else chr(65 + i)
        result.append({"key": key, "text": m.group(2).strip() if m else text})
    return result


class ExamsModule:
    name = "exams"
    version = "1.0.0"

    def register(self, ctx):
        self.ctx = ctx
        ctx.graders.update({t: grade_answer for t in TYPES})
        r = ctx.router
        r.add("GET", "/api/v1/teacher/questions", self.list_questions, "teacher")
        r.add("POST", "/api/v1/teacher/questions", self.create_question, "teacher")
        r.add("DELETE", "/api/v1/teacher/questions/:id", self.delete_question, "teacher")
        r.add("POST", "/api/v1/teacher/questions/import", self.import_questions, "teacher")
        r.add("GET", "/api/v1/teacher/templates/questions.xlsx", self.template, "teacher")
        r.add("GET", "/api/v1/teacher/exams", self.teacher_list, "teacher")
        r.add("POST", "/api/v1/teacher/exams", self.create_exam, "teacher")
        r.add("GET", "/api/v1/teacher/exams/:id", self.teacher_detail, "teacher")
        r.add("POST", "/api/v1/teacher/exams/:id/publish", self.publish, "teacher")
        r.add("POST", "/api/v1/teacher/answers/:id/review", self.review_answer, "teacher")
        r.add("GET", "/api/v1/teacher/exams/:id/export", self.export_scores, "teacher")
        r.add("GET", "/api/v1/student/exams", self.student_list, "public")
        r.add("GET", "/api/v1/student/exams/:id/paper", self.paper, "public")
        r.add("POST", "/api/v1/student/exams/:id/save", self.save_answers, "public")
        r.add("POST", "/api/v1/student/exams/:id/submit", self.submit, "public")
        r.add("GET", "/api/v1/student/exams/:id/result", self.student_result, "public")

    def question_dict(self, row):
        d = dict(row)
        d["options"], d["answers"] = json.loads(d["options"]), json.loads(d["answers"])
        d["class_ids"] = [x["class_id"] for x in self.ctx.db.query("SELECT class_id FROM question_classes WHERE question_id=?", (d["id"],))]
        return d

    def list_questions(self, req):
        rows = self.ctx.db.query("SELECT * FROM questions WHERE active=1 ORDER BY id DESC")
        result = []
        for row in rows:
            q = self.question_dict(row)
            if req.query.get("type") and q["type"] != req.query["type"]:
                continue
            if req.query.get("chapter") and req.query["chapter"].lower() not in q["chapter"].lower():
                continue
            if req.query.get("class_id") and q["class_ids"] and int(req.query["class_id"]) not in q["class_ids"]:
                continue
            result.append(q)
        return result

    def save_question_data(self, con, p, exclude_id=None):
        raw_type = TYPE_MAP.get(str(p.get("type", "")).strip(), str(p.get("type", "")).strip())
        if raw_type not in TYPES:
            raise ApiError(f"不支持的题型: {raw_type}")
        stem = str(p.get("stem", "")).strip()
        if not stem:
            raise ApiError("题干不能为空")
        options = parse_options(p.get("options", []), raw_type)
        answers = canonical_list(p.get("answers", p.get("answer", "")))
        if raw_type == "判断题":
            answers = [("A" if x in ("A", "对", "正确", "√", "true", "True") else "B") for x in answers]
        elif options:
            # 支持把答案写成选项文本，统一转为选项 key
            mapping = {o["text"]: o["key"] for o in options}
            answers = [mapping.get(a, a.upper() if len(a) == 1 else a) for a in answers]
        if not answers:
            raise ApiError(f"题目“{stem[:20]}”缺少标准答案")
        score = float(p.get("score", 5))
        if score <= 0:
            raise ApiError("题目分值必须大于 0")
        cid = exclude_id or con.execute("INSERT INTO questions(type,stem,options,answers,analysis,score,chapter,difficulty,active,created_at) VALUES(?,?,?,?,?,?,?,?,1,?)", (raw_type, stem, json.dumps(options, ensure_ascii=False), json.dumps(answers, ensure_ascii=False), str(p.get("analysis", "")), score, str(p.get("chapter", "")), str(p.get("difficulty", "普通")), now_iso())).lastrowid
        class_ids = p.get("class_ids") or []
        if isinstance(class_ids, str):
            class_ids = [int(x) for x in class_ids.split(",") if x.strip()]
        con.execute("DELETE FROM question_classes WHERE question_id=?", (cid,))
        for class_id in class_ids:
            con.execute("INSERT INTO question_classes(question_id,class_id) VALUES(?,?)", (cid, int(class_id)))
        if exclude_id:
            con.execute("UPDATE questions SET type=?,stem=?,options=?,answers=?,analysis=?,score=?,chapter=?,difficulty=? WHERE id=?", (raw_type, stem, json.dumps(options, ensure_ascii=False), json.dumps(answers, ensure_ascii=False), str(p.get("analysis", "")), score, str(p.get("chapter", "")), str(p.get("difficulty", "普通")), cid))
        return cid

    def create_question(self, req):
        with self.ctx.db.transaction() as con:
            cid = self.save_question_data(con, req.json())
        return self.question_dict(self.ctx.db.one("SELECT * FROM questions WHERE id=?", (cid,)))

    def delete_question(self, req):
        self.ctx.db.execute("UPDATE questions SET active=0 WHERE id=?", (int(req.params["id"]),))
        return {"deleted": True}

    def import_questions(self, req):
        files = req.files()
        if not files:
            raise ApiError("请选择题目导入文件")
        try:
            rows = read_table(files[0]["filename"], files[0]["data"])
        except ValueError as exc:
            raise ApiError(str(exc))
        start = 1 if rows and str(rows[0][0]).strip() in ("题型", "类型") else 0
        added, errors = 0, []
        with self.ctx.db.transaction() as con:
            for line, row in enumerate(rows[start:], start + 1):
                vals = [str(x).strip() for x in row] + [""] * 8
                try:
                    self.save_question_data(con, {"type": vals[0], "chapter": vals[1], "stem": vals[2], "options": vals[3], "answers": vals[4], "score": vals[5] or 5, "analysis": vals[6]})
                    added += 1
                except Exception as exc:
                    errors.append({"row": line, "message": getattr(exc, "message", str(exc))})
        return {"added": added, "errors": errors}

    def template(self, req):
        rows = [["题型", "章节", "题干", "选项（用|分隔）", "答案", "分值", "解析"],
                 ["单选题", "网络", "TCP 属于哪一层协议？", "A.网络接口层|B.网际层|C.传输层|D.应用层", "C", 5, "TCP 位于传输层"],
                 ["判断题", "网络", "IP 地址可以由任意字符串组成。", "", "错", 5, "IPv4 为点分十进制"],
                 ["多选题", "安全", "哪些属于强密码特征？", "A.足够长度|B.包含多种字符|C.所有网站同密码|D.定期更换", "A,B,D", 5, "多选全对得分"],
                 ["填空题", "网络", "万维网的英文缩写是（）。", "", "WWW|www", 5, "World Wide Web"]]
        return Response.file(to_xlsx(rows, "题库导入模板"), "题库导入模板.xlsx")

    def create_exam(self, req):
        p = req.json()
        title, class_ids, qids = str(p.get("title", "")).strip(), p.get("class_ids") or [], [int(x) for x in p.get("question_ids", [])]
        if not title or not class_ids or not qids:
            raise ApiError("考试名称、参考班级和题目不能为空")
        start_at, end_at = fmt_dt(p.get("start_at")), fmt_dt(p.get("end_at"))
        duration = int(p.get("duration_minutes", 45))
        try:
            sdt, edt = datetime.strptime(start_at, "%Y-%m-%d %H:%M:%S"), datetime.strptime(end_at, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise ApiError("考试时间格式不正确")
        if edt <= sdt or duration <= 0:
            raise ApiError("结束时间必须晚于开始时间，答题时长必须大于 0")
        questions = {q["id"]: q for q in self.ctx.db.query("SELECT * FROM questions WHERE active=1")}
        if any(qid not in questions for qid in qids):
            raise ApiError("所选题目中存在无效或已停用题目")
        with self.ctx.db.transaction() as con:
            eid = con.execute("INSERT INTO exams(title,start_at,end_at,duration_minutes,shuffle_questions,shuffle_options,show_score_on_submit,created_at) VALUES(?,?,?,?,?,?,?,?)", (title, start_at, end_at, duration, int(bool(p.get("shuffle_questions"))), int(bool(p.get("shuffle_options"))), int(bool(p.get("show_score_on_submit"))), now_iso())).lastrowid
            for cid in set(int(c) for c in class_ids):
                con.execute("INSERT INTO exam_classes(exam_id,class_id) VALUES(?,?)", (eid, cid))
            for index, qid in enumerate(qids, 1):
                q = questions[qid]
                score = float((p.get("scores") or {}).get(str(qid), q["score"]))
                con.execute("INSERT INTO exam_questions(exam_id,question_id,sort_no,type,stem,options,answers,analysis,score) VALUES(?,?,?,?,?,?,?,?,?)", (eid, qid, index, q["type"], q["stem"], q["options"], q["answers"], q["analysis"], score))
        self.ctx.events.emit("exam.published", {"exam_id": eid})
        return self.teacher_detail_by_id(eid)

    def exam_base(self, eid):
        exam = self.ctx.db.one("SELECT * FROM exams WHERE id=?", (eid,))
        if not exam:
            raise ApiError("考试不存在", 404)
        exam["class_ids"] = [x["class_id"] for x in self.ctx.db.query("SELECT class_id FROM exam_classes WHERE exam_id=?", (eid,))]
        exam["questions"] = self.ctx.db.query("SELECT id,question_id,sort_no,type,stem,score FROM exam_questions WHERE exam_id=? ORDER BY sort_no", (eid,))
        exam["submitted_count"] = self.ctx.db.one("SELECT COUNT(*) AS n FROM attempts WHERE exam_id=? AND status!='answering'", (eid,))["n"]
        return exam

    def teacher_list(self, req):
        return [self.exam_base(r["id"]) for r in self.ctx.db.query("SELECT id FROM exams ORDER BY id DESC")]

    def teacher_detail_by_id(self, eid):
        exam = self.exam_base(eid)
        exam["questions"] = [dict(q, options=json.loads(self.ctx.db.one("SELECT options FROM exam_questions WHERE id=?", (q["id"],))["options"])) for q in exam["questions"]]
        rows = self.ctx.db.query("""SELECT a.*,s.name AS student_name,c.name AS class_name FROM attempts a JOIN students s ON s.id=a.student_id JOIN classes c ON c.id=s.class_id
            WHERE a.exam_id=? ORDER BY a.score DESC,a.submitted_at""", (eid,))
        rank, prev_score = 0, object()
        for i, row in enumerate(rows, 1):
            if row["score"] != prev_score:
                rank, prev_score = i, row["score"]
            row["rank"] = rank
            row["answers"] = self.ctx.db.query("""SELECT ans.*,q.stem,q.type,q.score AS full_score,q.answers AS correct_answers,q.analysis FROM answers ans
                JOIN exam_questions q ON q.id=ans.exam_question_id WHERE ans.attempt_id=? ORDER BY q.sort_no""", (row["id"],))
            for ans in row["answers"]:
                ans["student_answer"] = json.loads(ans["student_answer"])
                ans["correct_answers"] = json.loads(ans["correct_answers"])
            row["question_order"] = json.loads(row["question_order"])
        return {"exam": exam, "attempts": rows}

    def teacher_detail(self, req):
        return self.teacher_detail_by_id(int(req.params["id"]))

    def publish(self, req):
        eid, p = int(req.params["id"]), req.json()
        exam = self.exam_base(eid)
        if datetime.now() < datetime.strptime(exam["end_at"], "%Y-%m-%d %H:%M:%S") and (p.get("answers") or p.get("rank")):
            raise ApiError("答案和排名只能在考试结束后发布")
        self.ctx.db.execute("UPDATE exams SET score_published=?,answers_published=?,rank_published=? WHERE id=?", (int(bool(p.get("score", exam["score_published"]))), int(bool(p.get("answers", exam["answers_published"]))), int(bool(p.get("rank", exam["rank_published"]))), eid))
        return self.exam_base(eid)

    def review_answer(self, req):
        aid, p = int(req.params["id"]), req.json()
        ans = self.ctx.db.one("SELECT * FROM answers WHERE id=?", (aid,))
        if not ans:
            raise ApiError("作答记录不存在", 404)
        score = max(0.0, float(p.get("score", 0)))
        full_score = self.ctx.db.one("SELECT score FROM exam_questions WHERE id=?", (ans["exam_question_id"],))["score"]
        self.ctx.db.execute("UPDATE answers SET score=?,is_correct=?,pending_review=0,reviewed=1,comment=? WHERE id=?", (score, int(score >= full_score), str(p.get("comment", ""))[:500], aid))
        self.recalc_attempt(ans["attempt_id"])
        return {"reviewed": True}

    def recalc_attempt(self, aid):
        rows = self.ctx.db.query("SELECT score,pending_review FROM answers WHERE attempt_id=?", (aid,))
        attempt = self.ctx.db.one("SELECT * FROM attempts WHERE id=?", (aid,))
        pending = sum(1 for r in rows if r["pending_review"])
        status = "已评分" if not pending and attempt["submitted_at"] else ("已交卷待复核" if attempt["submitted_at"] else attempt["status"])
        self.ctx.db.execute("UPDATE attempts SET score=?,pending_review=?,status=? WHERE id=?", (round(sum(r["score"] for r in rows), 2), pending, status, aid))

    def require_student_exam(self, req, eid):
        ctx = self.ctx.student_context(req.ip)
        if ctx["mode"] != "lesson" or not ctx.get("student"):
            raise ApiError("请先完成当前班级的座位绑定或签到", 403)
        class_id, student_id = ctx["lesson"]["class_id"], ctx["student"]["id"]
        exam = self.exam_base(eid)
        if class_id not in exam["class_ids"]:
            raise ApiError("当前班级不在本考试范围内", 403)
        return exam, student_id

    def student_list(self, req):
        ctx = self.ctx.student_context(req.ip)
        if ctx["mode"] != "lesson":
            return []
        cid = ctx["lesson"]["class_id"]
        sid = ctx["student"]["id"] if ctx.get("student") else None
        ids = self.ctx.db.query("SELECT DISTINCT e.id FROM exams e JOIN exam_classes ec ON ec.exam_id=e.id WHERE ec.class_id=? ORDER BY e.id DESC LIMIT 50", (cid,))
        result = []
        for row in ids:
            e = self.exam_base(row["id"])
            attempt = self.ctx.db.one("SELECT status,score,submitted_at FROM attempts WHERE exam_id=? AND student_id=?", (e["id"], sid)) if sid else None
            result.append({"id": e["id"], "title": e["title"], "start_at": e["start_at"], "end_at": e["end_at"], "duration_minutes": e["duration_minutes"], "attempt": attempt})
        return result

    def get_or_create_attempt(self, exam, student_id):
        attempt = self.ctx.db.one("SELECT * FROM attempts WHERE exam_id=? AND student_id=?", (exam["id"], student_id))
        now = datetime.now()
        if not attempt:
            if now < datetime.strptime(exam["start_at"], "%Y-%m-%d %H:%M:%S") or now >= datetime.strptime(exam["end_at"], "%Y-%m-%d %H:%M:%S"):
                raise ApiError("考试尚未开始或已经结束", 403)
            qs = exam["questions"]
            order = [q["id"] for q in qs]
            if exam["shuffle_questions"]:
                random.Random(student_id * 100003 + exam["id"]).shuffle(order)
            option_order = {}
            for q in qs:
                opts = [o["key"] for o in json.loads(self.ctx.db.one("SELECT options FROM exam_questions WHERE id=?", (q["id"],))["options"])]
                if exam["shuffle_options"]:
                    random.Random(student_id * 1009 + q["id"]).shuffle(opts)
                option_order[str(q["id"])] = opts
            deadline = min(now + timedelta(minutes=exam["duration_minutes"]), datetime.strptime(exam["end_at"], "%Y-%m-%d %H:%M:%S"))
            with self.ctx.db.transaction() as con:
                aid = con.execute("INSERT INTO attempts(exam_id,student_id,started_at,deadline_at,status,max_score,question_order,option_order) VALUES(?,?,?,?, 'answering',?,?,?)", (exam["id"], student_id, now.strftime("%Y-%m-%d %H:%M:%S"), deadline.strftime("%Y-%m-%d %H:%M:%S"), sum(q["score"] for q in qs), json.dumps(order), json.dumps(option_order))).lastrowid
                for q in qs:
                    con.execute("INSERT INTO answers(attempt_id,exam_question_id) VALUES(?,?)", (aid, q["id"]))
            attempt = self.ctx.db.one("SELECT * FROM attempts WHERE id=?", (aid,))
        elif attempt["status"] == "answering" and now >= datetime.strptime(attempt["deadline_at"], "%Y-%m-%d %H:%M:%S"):
            attempt = self.finish_attempt(exam, attempt)
        return attempt

    def paper(self, req):
        eid = int(req.params["id"])
        exam, student_id = self.require_student_exam(req, eid)
        attempt = self.get_or_create_attempt(exam, student_id)
        order = json.loads(attempt["question_order"])
        option_order = json.loads(attempt["option_order"])
        answers = {a["exam_question_id"]: json.loads(a["student_answer"]) for a in self.ctx.db.query("SELECT exam_question_id,student_answer FROM answers WHERE attempt_id=?", (attempt["id"],))}
        all_q = {q["id"]: q for q in self.ctx.db.query("SELECT * FROM exam_questions WHERE exam_id=?", (eid,))}
        items = []
        for qid in order:
            q = all_q[qid]
            opts = json.loads(q["options"])
            opts = sorted(opts, key=lambda o: option_order.get(str(qid), []).index(o["key"]) if o["key"] in option_order.get(str(qid), []) else 99)
            items.append({"id": q["id"], "type": q["type"], "stem": q["stem"], "score": q["score"], "options": opts, "answer": answers.get(q["id"], [])})
        return {"attempt": {"id": attempt["id"], "status": attempt["status"], "deadline_at": attempt["deadline_at"], "submitted_at": attempt["submitted_at"], "score": attempt["score"] if (attempt["status"] != "answering" and (exam["show_score_on_submit"] or exam["score_published"])) else None}, "questions": items}

    def save_answers(self, req):
        eid = int(req.params["id"])
        exam, student_id = self.require_student_exam(req, eid)
        attempt = self.get_or_create_attempt(exam, student_id)
        if attempt["status"] != "answering":
            return {"saved": False, "status": attempt["status"]}
        submitted = req.json().get("answers", {})
        with self.ctx.db.transaction() as con:
            for key, value in submitted.items():
                qid = int(key)
                row = con.execute("SELECT id FROM exam_questions WHERE id=? AND exam_id=?", (qid, eid)).fetchone()
                if row:
                    val = value if isinstance(value, list) else ([value] if value != "" else [])
                    con.execute("UPDATE answers SET student_answer=? WHERE attempt_id=? AND exam_question_id=?", (json.dumps(val, ensure_ascii=False), attempt["id"], qid))
        return {"saved": True, "server_time": now_iso()}

    def finish_attempt(self, exam, attempt):
        answers = self.ctx.db.query("SELECT * FROM answers WHERE attempt_id=?", (attempt["id"],))
        questions = {q["id"]: q for q in self.ctx.db.query("SELECT * FROM exam_questions WHERE exam_id=?", (exam["id"],))}
        with self.ctx.db.transaction() as con:
            for ans in answers:
                q = questions[ans["exam_question_id"]]
                given = json.loads(ans["student_answer"])
                grader = self.ctx.graders.get(q["type"], grade_answer)
                correct, answered, pending = grader(q["type"], json.loads(q["answers"]), given)
                awarded = round(q["score"] * correct, 2) if not pending else 0
                con.execute("UPDATE answers SET is_correct=?,score=?,pending_review=? WHERE id=?", (1 if (correct and not pending) else 0, awarded, int(pending), ans["id"]))
            con.execute("UPDATE attempts SET submitted_at=?,status='已交卷' WHERE id=?", (now_iso(), attempt["id"]))
        self.recalc_attempt(attempt["id"])
        self.ctx.events.emit("exam.submitted", {"exam_id": exam["id"], "student_id": attempt["student_id"]})
        return self.ctx.db.one("SELECT * FROM attempts WHERE id=?", (attempt["id"],))

    def submit(self, req):
        eid = int(req.params["id"])
        exam, student_id = self.require_student_exam(req, eid)
        self.save_answers(req)
        attempt = self.get_or_create_attempt(exam, student_id)
        if attempt["status"] == "answering":
            attempt = self.finish_attempt(exam, attempt)
        return self.result_payload(exam, attempt, student_id)

    def student_result(self, req):
        eid = int(req.params["id"])
        exam, student_id = self.require_student_exam(req, eid)
        attempt = self.ctx.db.one("SELECT * FROM attempts WHERE exam_id=? AND student_id=?", (eid, student_id))
        if not attempt:
            raise ApiError("尚未参加本考试", 404)
        return self.result_payload(exam, attempt, student_id)

    def result_payload(self, exam, attempt, student_id):
        submitted = attempt["status"] != "answering"
        show_score = bool(submitted and (exam["show_score_on_submit"] or exam["score_published"]))
        rows = self.ctx.db.query("SELECT ans.*,q.sort_no,q.stem,q.type,q.score AS full_score,q.answers AS correct_answers,q.analysis FROM answers ans JOIN exam_questions q ON q.id=ans.exam_question_id WHERE ans.attempt_id=? ORDER BY q.sort_no", (attempt["id"],))
        items = []
        for a in rows:
            item = {"exam_question_id": a["exam_question_id"], "sort_no": a["sort_no"], "stem": a["stem"], "type": a["type"], "full_score": a["full_score"], "my_answer": json.loads(a["student_answer"]), "pending_review": bool(a["pending_review"])}
            if exam["answers_published"]:
                item.update({"correct_answer": json.loads(a["correct_answers"]), "analysis": a["analysis"], "score": a["score"]})
            elif show_score:
                item["score"] = a["score"]
            items.append(item)
        rank = None
        if exam["rank_published"] and submitted:
            scores = self.ctx.db.query("SELECT student_id,score FROM attempts WHERE exam_id=? AND status!='answering' ORDER BY score DESC", (exam["id"],))
            for i, row in enumerate(scores, 1):
                if row["student_id"] == student_id:
                    rank = i
                    break
        return {"status": attempt["status"], "submitted_at": attempt["submitted_at"], "pending_review": bool(attempt["pending_review"]), "score": attempt["score"] if show_score else None, "max_score": attempt["max_score"] if show_score else None, "rank": rank, "answers_published": bool(exam["answers_published"]), "rank_published": bool(exam["rank_published"]), "items": items if (show_score or exam["answers_published"]) else []}

    def export_scores(self, req):
        data = self.teacher_detail_by_id(int(req.params["id"]))
        from ...core.excel import to_xlsx
        rows = [["姓名", "班级", "状态", "成绩", "满分", "待复核题数", "交卷时间"]]
        for a in data["attempts"]:
            rows.append([a["student_name"], a["class_name"], a["status"], a["score"], a["max_score"], a["pending_review"], a["submitted_at"] or ""])
        return Response.file(to_xlsx(rows, "考试成绩"), f"{data['exam']['title']}_成绩.xlsx")
