import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime

SCHEMA_VERSION = 2

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS schema_meta (version INTEGER NOT NULL);
INSERT INTO schema_meta(version) SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM schema_meta);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, role TEXT NOT NULL, expires_at TEXT NOT NULL, data TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS classes (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS students (id INTEGER PRIMARY KEY AUTOINCREMENT, class_id INTEGER NOT NULL REFERENCES classes(id), name TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(class_id,name));
CREATE TABLE IF NOT EXISTS rooms (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, rows INTEGER NOT NULL, cols INTEGER NOT NULL, corridors TEXT NOT NULL DEFAULT '[]', disabled TEXT NOT NULL DEFAULT '[]', podium_position TEXT NOT NULL DEFAULT 'top', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS seats (id INTEGER PRIMARY KEY AUTOINCREMENT, room_id INTEGER NOT NULL REFERENCES rooms(id), row_no INTEGER NOT NULL, col_no INTEGER NOT NULL, UNIQUE(room_id,row_no,col_no));
CREATE TABLE IF NOT EXISTS ip_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, room_id INTEGER NOT NULL REFERENCES rooms(id), name TEXT NOT NULL, start_ip TEXT NOT NULL, end_ip TEXT NOT NULL, exclude_ips TEXT NOT NULL DEFAULT '[]', method TEXT NOT NULL, start_corner TEXT NOT NULL DEFAULT 'top-left', status TEXT NOT NULL DEFAULT 'draft', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ip_bindings (id INTEGER PRIMARY KEY AUTOINCREMENT, plan_id INTEGER NOT NULL REFERENCES ip_plans(id) ON DELETE CASCADE, ip TEXT NOT NULL, seat_id INTEGER NOT NULL REFERENCES seats(id), UNIQUE(plan_id,ip), UNIQUE(plan_id,seat_id));
CREATE TABLE IF NOT EXISTS seat_assignments (id INTEGER PRIMARY KEY AUTOINCREMENT, class_id INTEGER NOT NULL REFERENCES classes(id), seat_id INTEGER NOT NULL REFERENCES seats(id), student_id INTEGER NOT NULL REFERENCES students(id), UNIQUE(class_id,seat_id), UNIQUE(class_id,student_id));
CREATE TABLE IF NOT EXISTS lessons (id INTEGER PRIMARY KEY AUTOINCREMENT, class_id INTEGER NOT NULL REFERENCES classes(id), room_id INTEGER NOT NULL REFERENCES rooms(id), title TEXT NOT NULL, status TEXT NOT NULL, command TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT, late_after_minutes INTEGER NOT NULL DEFAULT 10, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lesson_seats (id INTEGER PRIMARY KEY AUTOINCREMENT, lesson_id INTEGER NOT NULL REFERENCES lessons(id), seat_id INTEGER NOT NULL, student_id INTEGER, student_name TEXT, ip TEXT, UNIQUE(lesson_id,seat_id), UNIQUE(lesson_id,student_id));
CREATE TABLE IF NOT EXISTS attendance (id INTEGER PRIMARY KEY AUTOINCREMENT, lesson_id INTEGER NOT NULL REFERENCES lessons(id), student_id INTEGER NOT NULL, name TEXT NOT NULL, seat_id INTEGER, status TEXT NOT NULL, checked_at TEXT, source TEXT DEFAULT 'student', note TEXT DEFAULT '', UNIQUE(lesson_id,student_id));
CREATE TABLE IF NOT EXISTS homeworks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT DEFAULT '', class_id INTEGER NOT NULL REFERENCES classes(id), start_at TEXT NOT NULL, due_at TEXT, allow_late INTEGER DEFAULT 1, allow_repeat INTEGER DEFAULT 1, require_file INTEGER DEFAULT 1, allowed_exts TEXT NOT NULL DEFAULT '[]', max_file_mb INTEGER DEFAULT 100, max_per_upload INTEGER DEFAULT 3, max_total_files INTEGER DEFAULT 5, min_interval_sec INTEGER DEFAULT 30, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS homework_files (id INTEGER PRIMARY KEY AUTOINCREMENT, homework_id INTEGER NOT NULL REFERENCES homeworks(id), filename TEXT NOT NULL, stored_name TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS submissions (id INTEGER PRIMARY KEY AUTOINCREMENT, homework_id INTEGER NOT NULL REFERENCES homeworks(id), student_id INTEGER NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL, score REAL, comment TEXT DEFAULT '', created_at TEXT NOT NULL, reviewed_at TEXT, UNIQUE(homework_id,student_id,version));
CREATE TABLE IF NOT EXISTS submission_files (id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE, homework_id INTEGER NOT NULL, student_id INTEGER NOT NULL, filename TEXT NOT NULL, stored_name TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS student_quotas (homework_id INTEGER NOT NULL REFERENCES homeworks(id), student_id INTEGER NOT NULL, extra_files INTEGER NOT NULL DEFAULT 0, extra_submissions INTEGER NOT NULL DEFAULT 0, reset_interval_at TEXT, UNIQUE(homework_id,student_id));
CREATE TABLE IF NOT EXISTS homework_reads (homework_id INTEGER NOT NULL, student_id INTEGER NOT NULL, read_at TEXT NOT NULL, PRIMARY KEY(homework_id,student_id));
CREATE TABLE IF NOT EXISTS questions (id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL, stem TEXT NOT NULL, options TEXT NOT NULL DEFAULT '[]', answers TEXT NOT NULL DEFAULT '[]', analysis TEXT DEFAULT '', score REAL NOT NULL DEFAULT 5, chapter TEXT DEFAULT '', difficulty TEXT DEFAULT '普通', active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS question_classes (question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE, class_id INTEGER NOT NULL REFERENCES classes(id), PRIMARY KEY(question_id,class_id));
CREATE TABLE IF NOT EXISTS exams (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL, duration_minutes INTEGER NOT NULL, shuffle_questions INTEGER DEFAULT 0, shuffle_options INTEGER DEFAULT 0, show_score_on_submit INTEGER DEFAULT 0, score_published INTEGER DEFAULT 0, answers_published INTEGER DEFAULT 0, rank_published INTEGER DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS exam_classes (exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE, class_id INTEGER NOT NULL REFERENCES classes(id), PRIMARY KEY(exam_id,class_id));
CREATE TABLE IF NOT EXISTS exam_questions (id INTEGER PRIMARY KEY AUTOINCREMENT, exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE, question_id INTEGER NOT NULL, sort_no INTEGER NOT NULL, type TEXT NOT NULL, stem TEXT NOT NULL, options TEXT NOT NULL, answers TEXT NOT NULL, analysis TEXT DEFAULT '', score REAL NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, exam_id INTEGER NOT NULL REFERENCES exams(id), student_id INTEGER NOT NULL, started_at TEXT NOT NULL, deadline_at TEXT NOT NULL, submitted_at TEXT, status TEXT NOT NULL, score REAL, max_score REAL, pending_review INTEGER DEFAULT 0, question_order TEXT NOT NULL, option_order TEXT NOT NULL, UNIQUE(exam_id,student_id));
CREATE TABLE IF NOT EXISTS answers (id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE, exam_question_id INTEGER NOT NULL, student_answer TEXT NOT NULL DEFAULT '[]', is_correct INTEGER, score REAL DEFAULT 0, pending_review INTEGER DEFAULT 0, reviewed INTEGER DEFAULT 0, comment TEXT DEFAULT '', UNIQUE(attempt_id,exam_question_id));
CREATE TABLE IF NOT EXISTS audit_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT DEFAULT '', ip TEXT DEFAULT '', created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_attendance_lesson ON attendance(lesson_id);
CREATE INDEX IF NOT EXISTS idx_submission_hw_stu ON submission_files(homework_id,student_id);
"""


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Database:
    def __init__(self, path):
        self.path = str(path)
        self.write_lock = threading.RLock()
        con = self.connect()
        try:
            con.executescript(SCHEMA)
            from .migrations import apply_pending
            apply_pending(con)
            con.commit()
        finally:
            con.close()

    def connect(self):
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    @contextmanager
    def transaction(self):
        with self.write_lock:
            con = self.connect()
            try:
                con.execute("BEGIN IMMEDIATE")
                yield con
                con.commit()
            except Exception:
                con.rollback()
                raise
            finally:
                con.close()

    def query(self, sql, params=()):
        con = self.connect()
        try:
            return [dict(r) for r in con.execute(sql, params).fetchall()]
        finally:
            con.close()

    def one(self, sql, params=()):
        con = self.connect()
        try:
            row = con.execute(sql, params).fetchone()
            return dict(row) if row else None
        finally:
            con.close()

    def execute(self, sql, params=()):
        with self.transaction() as con:
            cur = con.execute(sql, params)
            return cur.lastrowid

    def get_setting(self, key, default=None):
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
