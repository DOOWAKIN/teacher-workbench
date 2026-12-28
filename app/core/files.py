import hashlib
import os
import re
import uuid
from pathlib import Path


def clean_filename(name):
    name = os.path.basename((name or "file").replace("\\", "/")).strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    return name[:180] or "file"


def ext_of(name):
    return Path(clean_filename(name)).suffix.lower()


def save_bytes(upload_dir, category, filename, data):
    target_dir = Path(upload_dir) / category
    target_dir.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}_{clean_filename(filename)}"
    target = target_dir / stored
    tmp = target.with_suffix(target.suffix + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(target)
    return stored, hashlib.sha256(data).hexdigest(), len(data)


def safe_child(directory, stored_name):
    base = Path(directory).resolve()
    target = (base / stored_name).resolve()
    if base not in target.parents:
        raise ValueError("非法文件路径")
    return target
