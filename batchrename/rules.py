"""Ordered, stateless rules. Only extension rules operate on the extension."""

import re
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

LABELS = (
    "替换文字",
    "正则替换",
    "删除文字",
    "添加前缀",
    "添加后缀",
    "插入文字",
    "按位置删除",
    "连续编号",
    "时间命名",
    "修改扩展名",
    "大小写转换",
    "整理空格",
)
CASES = ("大写", "小写", "首字母大写", "单词首字母大写")
SPACES = ("去除首尾空格", "删除全部空格", "替换空格")
MODES = ("替换原名", "追加到末尾", "插入到开头")
DATES = ("修改时间", "创建时间", "EXIF 拍摄时间")
EXIF = 2
FORMATS = (
    "%Y%m%d_%H%M%S",
    "%Y-%m-%d",
    "%Y-%m-%d_%H-%M-%S",
    "%Y%m%d",
    "%Y年%m月%d日",
    "%Y年%m月%d日_%H时%M分%S秒",
)


def _reference(match):
    value = match.group(1)
    return "$" if value == "$" else rf"\g<{value.strip('{}')}>"


@lru_cache(maxsize=128)
def replacement(pattern, template):
    """Compile and check references even when the file list is empty."""
    try:
        regex = re.compile(pattern)
    except (re.error, OverflowError, RecursionError, ValueError) as exc:
        pos = getattr(exc, "pos", None)
        location = f"（第 {pos + 1} 个字符）" if pos is not None else ""
        raise ValueError(f"正则表达式无效{location}，请检查括号、转义和量词") from exc
    template = re.sub(r"\$(\$|[0-9]+|\{\w+\})", _reference, template)
    try:
        regex.sub(template, "")
    except (re.error, IndexError, OverflowError, ValueError) as exc:
        raise ValueError("替换内容无效，请检查分组引用和转义") from exc
    return regex, template


@lru_cache(maxsize=128)
def date_format(fmt):
    if fmt == "年月日_时分秒":
        return FORMATS[0]
    if "%" not in fmt:
        tokens = {
            "yyyy": "%Y",
            "YYYY": "%Y",
            "MM": "%m",
            "dd": "%d",
            "DD": "%d",
            "HH": "%H",
            "mm": "%M",
            "ss": "%S",
        }
        fmt = re.sub("|".join(tokens), lambda m: tokens[m[0]], fmt)
    # Reject unsupported directives before calling the platform's strftime.
    if not re.fullmatch(r"(?:[^%\x00]|%[YymdHMSfjwUWIp%])+", fmt) or not re.search(
        r"%[YymdHMSfjwUWIp]", fmt.replace("%%", "")
    ):
        raise ValueError("时间格式无效，请使用 %Y%m%d_%H%M%S 等格式")
    return fmt


def rule_error(rules):
    for i, rule in enumerate(rules, 1):
        try:
            if rule.kind == "正则替换" and rule.text:
                replacement(rule.text, rule.other)
            elif rule.kind == "时间命名":
                date_format(rule.fmt)
        except ValueError as exc:
            return f"第 {i} 步 · {exc}"
    return ""


@dataclass(frozen=True)
class Rule:
    kind: str
    text: str = ""
    other: str = ""
    start: int = 1
    step: int = 1
    width: int = 3
    mode: int = 0
    date: int = 0
    fmt: str = FORMATS[0]

    def apply(self, s, ext, index, created, modified, taken=None):
        pos = max(self.start - 1, 0)
        match self.kind:
            case "正则替换":
                if self.text:
                    regex, template = replacement(self.text, self.other)
                    s = regex.sub(template, s)
            case "替换文字" | "删除文字":
                if self.text:
                    s = s.replace(
                        self.text, self.other if self.kind == "替换文字" else ""
                    )
            case "添加前缀":
                s = self.text + s
            case "添加后缀":
                s += self.text
            case "插入文字":
                s = s[:pos] + self.text + s[pos:]
            case "按位置删除":
                s = s[:pos] + s[pos + self.width :]
            case "连续编号" | "时间命名":
                if self.kind == "连续编号":
                    token = str(self.start + self.step * index).zfill(self.width)
                else:
                    stamp = taken if self.date == EXIF else None
                    if stamp is None:
                        stamp = datetime.fromtimestamp(
                            created if self.date == 1 else modified
                        )
                    token = stamp.strftime(date_format(self.fmt))
                token = self.text + token + self.other
                s = (token, s + token, token + s)[self.mode]
            case "修改扩展名":
                value = self.text.removeprefix(".")
                ext = "." + value if value else ""
            case "大小写转换":
                s = (str.upper, str.lower, str.capitalize, str.title)[self.mode](s)
            case "整理空格":
                s = (
                    s.strip()
                    if self.mode == 0
                    else re.sub(r"\s", lambda _: self.text if self.mode == 2 else "", s)
                )
            case _:
                raise ValueError("未知规则")
        return s, ext


def render(name, rules, index, created, modified, taken=None):
    p = Path(name)
    s, ext = p.stem, p.suffix
    for rule in rules:
        s, ext = rule.apply(s, ext, index, created, modified, taken)
    return s + ext, bool(s)


def natural(name):
    return tuple(
        int(x) if i % 2 else x.casefold()
        for i, x in enumerate(re.split(r"([0-9]+)", name))
    )
