from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from .files import Source, invalid, key
from .photos import taken_at
from .rules import EXIF, natural, render, rule_error

OK, SAME, CONFLICT, BAD, ERROR = "正常", "无变化", "重名冲突", "非法名称", "文件异常"
ORDERS = ("导入顺序", "原名升序", "原名降序")
FALLBACK = "无有效 EXIF 拍摄时间，已使用文件修改时间"


@dataclass(frozen=True)
class Row:
    source: Source
    name: str
    state: str = OK
    detail: str = ""

    @property
    def target(self):
        return self.source.path.with_name(self.name)


def check(pairs, verify=True):
    """Resolve occupied targets, including chains blocked by a stationary item."""
    rows = []
    wanted = Counter()
    dependents = defaultdict(list)
    seen = set()
    for source, name in pairs:
        p = source.path
        issue = invalid(name, p.parent)
        row = Row(source, name)
        if key(p) in seen:
            raise ValueError(f"重复的源文件 {p.name}")
        seen.add(key(p))
        if issue:
            row = Row(source, name, BAD, issue)
        elif name == p.name:
            row = Row(source, name, SAME)
        else:
            wanted[key(row.target)] += 1
            dependents[key(row.target)].append(len(rows))
        if verify:
            try:
                source.verify()
            except (OSError, ValueError) as e:
                row = Row(source, name, ERROR, str(e))
        rows.append(row)
    blocked = []
    for i, r in enumerate(rows):
        if r.state == OK:
            target = key(r.target)
            if wanted[target] > 1:
                rows[i] = Row(r.source, r.name, CONFLICT, "多项指向同一目标")
            elif target not in seen:
                try:
                    r.target.lstat()
                except FileNotFoundError:
                    pass
                except OSError as e:
                    rows[i] = Row(r.source, r.name, ERROR, str(e))
                else:
                    rows[i] = Row(r.source, r.name, CONFLICT, "目标已存在")
        if rows[i].state != OK:
            blocked.append(key(r.source.path))
    while blocked:
        for i in dependents[blocked.pop()]:
            r = rows[i]
            if r.state == OK:
                rows[i] = Row(r.source, r.name, CONFLICT, "目标未腾空")
                blocked.append(key(r.source.path))
    return rows


def number_duplicates(pairs):
    """Allocate date targets per directory and preserve already-correct numbers."""
    moving = {key(f.path) for f, _ in pairs}
    groups = defaultdict(list)
    for index, (f, name) in enumerate(pairs):
        if not invalid(name, f.path.parent):
            groups[key(f.path.with_name(name))].append(index)

    def numbered(name, n):
        if not n:
            return name
        parts = Path(name)
        return f"{parts.stem}_{n:03}{parts.suffix}"

    for indices in groups.values():
        first, base = pairs[indices[0]]
        slots = {}
        n = -1
        while len(slots) < len(indices):
            n += 1
            path = first.path.with_name(numbered(base, n))
            target = key(path)
            if n and target in groups:
                continue
            if target not in moving:
                try:
                    path.lstat()
                except OSError:
                    # check() still reports access errors and late conflicts.
                    pass
                else:
                    continue
            slots[target] = n

        # Sorting changes after a rename. Keep a matching slot with its owner
        # so the next preview won't propose swapping numbered siblings.
        assigned = {}
        for i in indices:
            source = key(pairs[i][0].path)
            if source in slots:
                assigned[i] = slots.pop(source)
        remaining = iter(slots.values())
        for i in indices:
            f, name = pairs[i]
            n = assigned[i] if i in assigned else next(remaining)
            pairs[i] = f, numbered(name, n)
    return pairs


def preview(sources, rules, order=0):
    if order:
        sources = sorted(
            sources,
            key=lambda f: (natural(f.path.name), key(f.path)),
            reverse=order == 2,
        )

    issue = rule_error(rules)
    if issue:
        return [Row(f, f.path.name, BAD, issue) for f in sources]

    dates = [rule for rule in rules if rule.kind == "时间命名"]
    use_exif = any(rule.date == EXIF for rule in dates)
    fallback = set()

    def compute(f, i):
        sig = f.signature
        taken = taken_at(f) if use_exif else None
        if use_exif and taken is None:
            fallback.add(i)
        name, valid = render(f.path.name, rules, i, sig[4] / 1e9, sig[3] / 1e9, taken)
        return f, name if valid else ""

    pairs = (compute(f, i) for i, f in enumerate(sources))
    rows = check(number_duplicates(list(pairs)) if dates else pairs)
    for i in fallback:
        if not rows[i].detail:
            rows[i] = replace(rows[i], detail=FALLBACK)
    return rows
