"""离线恢复工具：请先停止服务，再运行 python tools/restore_backup.py <备份包路径>。"""
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def main():
    if len(sys.argv) < 2:
        raise SystemExit("用法: python tools/restore_backup.py <备份包.zip>")
    package = Path(sys.argv[1]).resolve()
    if not package.is_file():
        raise SystemExit("备份文件不存在")
    with zipfile.ZipFile(package) as z:
        manifest = json.loads(z.read("manifest.json"))
        for arc, expected in manifest["files"].items():
            if hashlib.sha256(z.read(arc)).hexdigest() != expected:
                raise SystemExit(f"校验失败: {arc}")
        if Path.cwd() == ROOT:
            pass
        tmp = Path(tempfile.mkdtemp(prefix="tw_restore_"))
        try:
            z.extractall(tmp)
            con = sqlite3.connect(tmp / "database/workbench.db")
            check = con.execute("PRAGMA integrity_check").fetchone()[0]
            con.close()
            if check != "ok":
                raise SystemExit("数据库完整性检查失败")
            backup_current = DATA / f"pre_restore_{manifest['created_at'][:10]}.db"
            if (DATA / "workbench.db").exists():
                src = sqlite3.connect(DATA / "workbench.db")
                dst = sqlite3.connect(backup_current)
                src.backup(dst)
                dst.close()
                src.close()
            shutil.copy2(tmp / "database/workbench.db", DATA / "workbench.db")
            if (tmp / "uploads").exists():
                shutil.copytree(tmp / "uploads", DATA / "uploads", dirs_exist_ok=True)
            if (tmp / "config.json").exists():
                shutil.copy2(tmp / "config.json", DATA / "config.json")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print("恢复完成，原数据库已备份到", backup_current)


if __name__ == "__main__":
    main()
