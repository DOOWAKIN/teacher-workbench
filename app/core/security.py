import hashlib
import hmac
import secrets
from datetime import datetime, timedelta


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
    return f"{salt}${digest}"


def verify_password(password, encoded):
    try:
        salt, expected = encoded.split("$", 1)
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000).hex()
    return hmac.compare_digest(actual, expected)


class SessionStore:
    def __init__(self, db, hours=12):
        self.db, self.hours = db, hours

    def create(self, role="teacher", data=None):
        import json
        token = secrets.token_urlsafe(32)
        expires = (datetime.now() + timedelta(hours=self.hours)).strftime("%Y-%m-%d %H:%M:%S")
        self.db.execute("INSERT INTO sessions(token,role,expires_at,data) VALUES(?,?,?,?)", (token, role, expires, json.dumps(data or {})))
        return token

    def get(self, token):
        if not token:
            return None
        row = self.db.one("SELECT * FROM sessions WHERE token=? AND expires_at>?", (token, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        return row

    def delete(self, token):
        if token:
            self.db.execute("DELETE FROM sessions WHERE token=?", (token,))
