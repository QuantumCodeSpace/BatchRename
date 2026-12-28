import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path


def key(path):
    return str(path.absolute()).casefold()


def invalid(name, parent):
    if not name or name in (".", ".."):
        return "文件名为空"
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        return "包含非法字符"
    if name.endswith((" ", ".")):
        return "结尾有空格或句点"
    if re.fullmatch(
        r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]",
        name.split(".")[0].rstrip(),
        re.IGNORECASE,
    ):
        return "Windows 保留名称"
    if len(name.encode("utf-16-le")) > 510:
        return "名称超过 255 个字符单位"
    if len(str(parent / name).encode("utf-16-le")) >= 65534:
        return "路径过长"
    return ""


@dataclass(frozen=True)
class Source:
    path: Path
    signature: tuple

    @classmethod
    def read(cls, path):
        path = Path(path).absolute()
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
            raise ValueError("仅支持普通文件，跳过链接或重解析点")
        return cls(
            path,
            (
                st.st_dev,
                st.st_ino,
                st.st_size,
                st.st_mtime_ns,
                getattr(st, "st_birthtime_ns", st.st_ctime_ns)
                if os.name == "nt"
                else 0,
            ),
        )

    def verify(self):
        if Source.read(self.path).signature != self.signature:
            raise ValueError(f"{self.path.name} 已被替换或修改，请重新导入")


def scan(paths, recursive=False):
    result = {}
    errors = []

    def error(exc):
        errors.append(str(exc))

    def add(p):
        try:
            result.setdefault(key(p), Source.read(p))
        except (OSError, ValueError) as exc:
            error(f"{p.name} · {exc}")

    for item in paths:
        p = Path(item).absolute()
        if not p.is_dir():
            add(p)
            continue
        if p.is_symlink() or p.is_junction():
            error(f"{p.name} · 跳过链接目录")
            continue
        for root, dirs, names in os.walk(p, onerror=error):
            base = Path(root)
            dirs[:] = sorted(
                d
                for d in dirs
                if recursive
                and not (base / d).is_junction()
                and not (base / d).is_symlink()
            )
            for name in sorted(names, key=str.casefold):
                add(base / name)
    return list(result.values()), errors
