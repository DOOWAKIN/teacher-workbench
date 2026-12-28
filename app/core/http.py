import json
import mimetypes
import re
from email.parser import BytesParser
from email.policy import default
from urllib.parse import parse_qs, urlsplit
from http.cookies import SimpleCookie


class ApiError(Exception):
    def __init__(self, message, status=400, code="BAD_REQUEST", details=None):
        super().__init__(message)
        self.message, self.status, self.code, self.details = message, status, code, details


class Request:
    def __init__(self, handler):
        self.handler = handler
        self.method = handler.command
        parsed = urlsplit(handler.path)
        self.path = parsed.path
        self.query = {k: v[-1] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
        self.headers = handler.headers
        self.ip = handler.client_address[0]
        self.params = {}
        self.ctx = None
        self.cookies = {}
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
            self.cookies = {k: m.value for k, m in cookie.items()}
        except Exception:
            pass
        self._body = None
        self._json = None
        self._form = None
        self._files = None

    def body(self, max_bytes=320 * 1024 * 1024):
        if self._body is None:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > max_bytes:
                raise ApiError("请求体过大", 413, "PAYLOAD_TOO_LARGE")
            self._body = self.handler.rfile.read(length) if length else b""
        return self._body

    def json(self):
        if self._json is None:
            raw = self.body()
            if not raw:
                self._json = {}
            else:
                try:
                    self._json = json.loads(raw.decode("utf-8"))
                except Exception:
                    raise ApiError("JSON 数据格式错误")
        return self._json if isinstance(self._json, dict) else {}

    def multipart(self):
        if self._form is not None:
            return
        content_type = self.headers.get("Content-Type", "")
        if not content_type.lower().startswith("multipart/form-data"):
            raise ApiError("请使用表单上传文件")
        raw = b"Content-Type: " + content_type.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + self.body()
        msg = BytesParser(policy=default).parsebytes(raw)
        form, files = {}, []
        if not msg.is_multipart():
            raise ApiError("无法解析上传内容")
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            filename = part.get_filename()
            data = part.get_payload(decode=True) or b""
            if filename is not None:
                if filename:
                    files.append({"field": name or "files", "filename": filename, "data": data})
            elif name:
                value = data.decode(part.get_content_charset() or "utf-8", errors="replace")
                if name in form:
                    old = form[name]
                    form[name] = (old if isinstance(old, list) else [old]) + [value]
                else:
                    form[name] = value
        self._form, self._files = form, files

    def form(self):
        self.multipart()
        return self._form

    def files(self):
        self.multipart()
        return self._files

    def json_or_form(self):
        ct = self.headers.get("Content-Type", "")
        if ct.startswith("multipart/"):
            form = dict(self.form())
            payload = form.get("payload", "{}")
            try:
                base = json.loads(payload)
            except Exception:
                raise ApiError("payload 字段不是有效 JSON")
            for k, v in form.items():
                if k != "payload":
                    base.setdefault(k, v)
            return base
        if "application/x-www-form-urlencoded" in ct:
            return {k: v[-1] for k, v in parse_qs(self.body().decode()).items()}
        return self.json()


class Response:
    def __init__(self, data=None, status=200, headers=None):
        self.data, self.status, self.headers = data, status, headers or []
        if isinstance(data, (dict, list)):
            self.body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
            self.content_type = "application/json; charset=utf-8"
        elif isinstance(data, str):
            self.body = data.encode("utf-8")
            self.content_type = "text/plain; charset=utf-8"
        elif data is None:
            self.body, self.content_type = b"", "application/octet-stream"
        else:
            self.body = data
            self.content_type = "application/octet-stream"

    @classmethod
    def file(cls, content, filename, content_type=None):
        from urllib.parse import quote
        fallback = re.sub(r"[^A-Za-z0-9._-]", "_", filename) or "download"
        disp = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"
        r = cls(content)
        r.headers = [("Content-Disposition", disp)]
        r.content_type = content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return r


class Router:
    def __init__(self):
        self.routes = []

    def add(self, method, pattern, handler, auth="public"):
        # 支持 /resource/:id 形式，同时避免正则特殊字符问题
        parts = []
        for seg in pattern.strip("/").split("/"):
            if seg.startswith(":"):
                name = seg[1:]
                parts.append(fr"(?P<{name}>[^/]+)")
            else:
                parts.append(re.escape(seg))
        regex = "^/" + "/".join(parts) + "$"
        self.routes.append((method.upper(), re.compile(regex), handler, auth))

    def match(self, method, path):
        allowed = False
        for m, regex, handler, auth in self.routes:
            found = regex.match(path)
            if found:
                allowed = True
                if m == method.upper():
                    return handler, found.groupdict(), auth
        if allowed:
            raise ApiError("该地址不支持此请求方法", 405, "METHOD_NOT_ALLOWED")
        return None
