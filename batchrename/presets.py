"""Named rule lists in the portable data directory. No file list is saved."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from .preview import ORDERS
from .rules import CASES, DATES, LABELS, MODES, SPACES, Rule, rule_error


@dataclass(frozen=True)
class Preset:
    rules: tuple[Rule, ...]
    order: int = 0


def validate(name, preset):
    if (
        not isinstance(name, str)
        or not name.strip()
        or name != name.strip()
        or len(name) > 64
        or not name.isprintable()
    ):
        raise ValueError("请输入 1 至 64 个可见字符作为预设名称")
    if (
        not preset.rules
        or type(preset.order) is not int
        or preset.order not in range(len(ORDERS))
    ):
        raise ValueError("请至少添加一条规则并选择编号顺序")
    for r in preset.rules:
        if r.kind not in LABELS or any(
            not isinstance(s, str) or len(s.encode("utf-16-le")) > 510 or "\0" in s
            for s in (r.text, r.other, r.fmt)
        ):
            raise ValueError("预设包含未知规则或无效文字")
        modes = {
            "连续编号": MODES,
            "时间命名": MODES,
            "大小写转换": CASES,
            "整理空格": SPACES,
        }
        limits = (
            (r.date, 0, len(DATES) - 1),
            (r.mode, 0, len(modes.get(r.kind, (0,))) - 1),
            (r.step, -999999, 999999),
            (
                r.start,
                1 if r.kind in ("插入文字", "按位置删除") else 0,
                999 if r.kind in ("插入文字", "按位置删除") else 999999999,
            ),
            (r.width, 1, 999 if r.kind == "按位置删除" else 20),
        )
        if any(type(n) is not int or not lo <= n <= hi for n, lo, hi in limits):
            raise ValueError("预设的规则参数超出范围")
    issue = rule_error(preset.rules)
    if issue:
        raise ValueError(issue)


class PresetStore:
    def __init__(self, path):
        self.path = Path(path)

    def read(self):
        try:
            raw = self.path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return {}
        except UnicodeDecodeError as exc:
            raise ValueError("请检查 data/presets.json 是否使用 UTF-8 编码。") from exc
        try:
            doc = json.loads(raw)
            if doc["version"] != 1 or not isinstance(doc["presets"], dict):
                raise ValueError
            result = {}
            for name, item in doc["presets"].items():
                rules = tuple(Rule(**fields) for fields in item["rules"])
                preset = Preset(rules, item["order"])
                validate(name, preset)
                result[name] = preset
            return result
        except (TypeError, KeyError, ValueError, RecursionError) as exc:
            raise ValueError(
                "预设文件格式无效，请备份并检查 data/presets.json。"
            ) from exc

    def save(self, name, preset):
        validate(name, preset)
        presets = self.read()
        presets[name] = preset
        self._write(presets)

    def delete(self, name):
        presets = self.read()
        if name not in presets:
            raise ValueError("该预设已不存在")
        del presets[name]
        self._write(presets)

    def _write(self, presets):
        data = {"version": 1, "presets": {k: asdict(v) for k, v in presets.items()}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.path.parent) as staging:
            path = Path(staging) / self.path.name
            path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            path.replace(self.path)
