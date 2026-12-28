"""Two phases on the same volume. No copying, replacing or deleting files."""

import logging
import os
from pathlib import Path
from uuid import uuid4

from .files import Source, key
from .preview import OK, SAME, check

log = logging.getLogger("batchrename")


def move(src, dst, signature):
    if os.name != "nt":
        raise OSError("仅支持 Windows 非覆盖重命名")
    if src.parent != dst.parent or src.parent != dst.parent.absolute():
        raise ValueError("不允许移动目录")
    Source(src, signature).verify()
    # On Windows Path.rename uses MoveFileExW without MOVEFILE_REPLACE_EXISTING.
    src.rename(dst)


class Engine:
    def __init__(self, history, protected=()):
        self.history = history
        self.protected = [p.resolve() for p in protected]

    def execute(self, rows, progress=None):
        if any(r.state not in (OK, SAME) for r in rows):
            raise ValueError("请先解决预览中的问题")
        return self.run(
            [(r.source, r.name) for r in rows if r.state == OK], None, progress
        )

    def undo(self, progress=None):
        num = self.history.latest()
        if not num:
            raise ValueError("没有可撤销的操作")
        _, plan = self.history.get(num)
        return self.run(
            [(Source(dst, f.signature), f.path.name) for f, _, dst in plan],
            num,
            progress,
        )

    def run(self, pairs, parent=None, progress=None):
        if not pairs:
            raise ValueError("没有待修改文件")
        tag = uuid4().hex[:16]
        plan = []
        for i, (f, name) in enumerate(pairs):
            if any(f.path.resolve().is_relative_to(base) for base in self.protected):
                raise ValueError(f"{f.path.name} 属于程序或历史目录")
            if f.path.name == name or Path(name).name != name or not name:
                raise ValueError(f"无效目标 {name}")
            plan.append(
                (f, f.path.with_name(f".br-{tag}-{i}.tmp"), f.path.with_name(name))
            )
        num = self.history.begin(plan, parent)
        log.info("batch %d start total=%d undo=%s", num, len(plan), parent)
        staged = set()
        done = set()
        current = ""
        try:
            for row in check(pairs):
                if row.state != OK:
                    raise ValueError(
                        f"{row.source.path.name} → {row.name} · {row.state} {row.detail}"
                    )
            for phase in range(2):
                for i, (f, tmp, dst) in enumerate(plan):
                    a, b = (tmp, dst) if phase else (f.path, tmp)
                    current = f"{f.path} → {dst.name}"
                    move(a, b, f.signature)
                    (done if phase else staged).add(i)
                    if progress:
                        progress(phase * len(plan) + i + 1, len(plan) * 2)
            self.history.finish(num, "完成", parent=parent)
        except Exception as exc:
            msg = f"{current} {exc}".strip()
            log.error("batch %d failed %s", num, msg)
            self.rollback(num, plan, staged, done, msg)
            raise RuntimeError(f"未执行或已回滚 · {msg}") from exc
        log.info("batch %d complete", num)
        return {key(f.path): dst for f, _, dst in plan}

    def rollback(self, num, plan, staged, done, reason):
        problems = []
        for i in sorted(done, reverse=True):
            f, tmp, dst = plan[i]
            try:
                move(dst, tmp, f.signature)
            except Exception as e:
                log.exception("batch %d rollback to temporary name failed", num)
                problems.append(f"{dst} · {e}")
            else:
                done.remove(i)
        for i in sorted(staged - done, reverse=True):
            f, tmp, _ = plan[i]
            try:
                move(tmp, f.path, f.signature)
            except Exception as e:
                log.exception("batch %d rollback to original name failed", num)
                problems.append(f"{tmp} → {f.path} · {e}")
        if problems:
            msg = reason + "\n" + "\n".join(problems)
            self.history.finish(num, "待恢复", msg)
            raise RuntimeError(f"批次 #{num} 待恢复，请检查操作历史\n{msg}")
        self.history.finish(num, "已回滚" if staged else "失败", reason)

    def recover(self):
        num = self.history.pending()
        if not num:
            raise ValueError("没有待恢复批次")
        record, plan = self.history.get(num)
        # Locate each original by both identity and exact spelling, including case-only moves.
        staged, done = set(), set()
        listings = {}
        for i, (f, tmp, dst) in enumerate(plan):
            folder = f.path.parent
            if folder not in listings:
                listings[folder] = {p.name for p in folder.iterdir()}
            hits = []
            for path in (f.path, tmp, dst):
                if (
                    path.name in listings[folder]
                    and Source.read(path).signature == f.signature
                ):
                    hits.append(path.name)
            if len(hits) != 1:
                raise ValueError(f"无法唯一定位 {f.path}，请检查历史路径与文件状态")
            if hits[0] != f.path.name:
                staged.add(i)
            if hits[0] == dst.name:
                done.add(i)
        self.rollback(num, plan, staged, done, record["reason"] or "恢复中断操作")
        return {}
