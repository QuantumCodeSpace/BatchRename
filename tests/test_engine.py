import os

import pytest

from batchrename.engine import Engine
from batchrename.files import scan
from batchrename.history import History
from batchrename.preview import BAD, CONFLICT, ERROR, SAME, check, preview
from batchrename.rules import Rule as R


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "文件"
    root.mkdir()

    def make(*names):
        for name in names:
            (root / name).write_text(name, encoding="utf8")
        return scan([root / n for n in names])[0]

    return Engine(History(tmp_path / "data.db")), root, make


def test_single(env):
    e, p, m = env
    rows = preview(m("旧.txt"), [R("替换文字", "旧", "新")])
    assert (p / "旧.txt").exists() and not (p / "新.txt").exists()
    e.execute(rows)
    assert (p / "新.txt").read_text(encoding="utf8") == "旧.txt"


def test_batch_history(env):
    e, p, m = env
    names = ["中文 🐼 +&.png", "foo [01].txt"]
    rows = preview(m(*names), [R("添加前缀", "前"), R("添加后缀", "后")])
    progress = []
    e.execute(rows, lambda a, b: progress.append((a, b)))
    assert progress == [(1, 4), (2, 4), (3, 4), (4, 4)]
    assert (p / "前中文 🐼 +&后.png").exists()
    e.execute(preview(scan([p])[0], [R("修改扩展名", "JPG")]))
    assert len(list(p.glob("*.jpg"))) == 2
    e = Engine(History(e.history.path))
    e.undo()
    e.undo()
    assert sorted(f.name for f in p.iterdir()) == sorted(names)
    assert len(e.history.list()) == 4 and not e.history.latest()


def test_order(env):
    e, p, m = env
    rows = preview(
        m("A10.jpg", "A2.jpg", "A1.jpg"),
        [R("连续编号", "照片_", start=7, step=3, width=4)],
        1,
    )
    assert [r.name for r in rows] == ["照片_0007.jpg", "照片_0010.jpg", "照片_0013.jpg"]
    e.execute(rows)
    assert (p / "照片_0010.jpg").read_bytes() == b"A2.jpg"


def test_chain(env):
    _, _, m = env
    f = m("  Ab cd.txt")
    rules = [
        R("整理空格"),
        R("删除文字", "b"),
        R("插入文字", "1", start=2),
        R("按位置删除", start=4, width=1),
        R("整理空格", "_", mode=2),
        R("大小写转换", mode=0),
        R("修改扩展名", ".md"),
    ]
    assert preview(f, rules)[0].name == "A1_D.md"
    assert preview(f, [R("整理空格", mode=1)])[0].name == "Abcd.txt"


@pytest.mark.parametrize(
    "name",
    [
        "CON",
        "NUL.txt",
        "COM².txt",
        "a?",
        "a:",
        "a/b",
        "a\\b",
        "x.",
        "end ",
        "\x02",
        "🐼" * 128,
        "",
    ],
)
def test_bad(env, name):
    _, _, m = env
    assert check([(m("a")[0], name)])[0].state == BAD


def test_conflicts(env):
    _, _, m = env
    a, b, c = m("a", "b", "c")
    assert [r.state for r in check([(a, "b"), (b, "c"), (c, "c")])] == [
        CONFLICT,
        CONFLICT,
        SAME,
    ]
    assert all(r.state == CONFLICT for r in check([(a, "X"), (b, "x")]))
    assert check([(a, "C")])[0].state == CONFLICT
    assert preview([a], [])[0].state == SAME


def test_swap(env):
    e, p, m = env
    a, b = m("a", "b")
    e.run([(a, "b"), (b, "a")])
    assert (p / "b").read_bytes() == b"a"
    e.undo()
    assert (p / "b").read_bytes() == b"b"


def test_case(env):
    e, p, m = env
    e.run([(m("abc")[0], "ABC")])
    assert next(p.iterdir()).name == "ABC"
    e.undo()
    assert next(p.iterdir()).name == "abc"


def test_undo_blocked(env):
    e, p, m = env
    e.run([(m("a")[0], "b")])
    (p / "a").write_bytes(b"external")
    with pytest.raises(RuntimeError, match="重名冲突"):
        e.undo()
    assert (p / "a").read_bytes() == b"external"
    (p / "b").unlink()
    with pytest.raises(RuntimeError, match="文件异常"):
        e.undo()


def test_late_conflict(env):
    e, p, m = env
    rows = preview(m("a"), [R("添加后缀", "b")])
    m("ab")
    with pytest.raises(RuntimeError):
        e.execute(rows)
    assert (p / "ab").read_bytes() == b"ab"


def test_locked(env):
    e, p, m = env
    a, b = m("a", "b")
    with (p / "b").open("rb"), pytest.raises(RuntimeError):
        e.run([(a, "x"), (b, "y")])
    assert {f.name for f in p.iterdir()} == {"a", "b"}
    assert e.history.list()[0]["status"] == "已回滚"


def test_race(env):
    e, p, m = env
    a, b = m("a", "b")

    def race(n, total):
        if n == 3:
            m("y")

    with pytest.raises(RuntimeError):
        e.run([(a, "x"), (b, "y")], progress=race)
    assert (p / "y").read_bytes() == b"y" and (p / "a").exists() and (p / "b").exists()
    assert not list(p.glob(".br-*"))


def test_recovery(env):
    e, p, m = env
    a, b = m("a", "b")
    e.history.begin([(a, p / "tmp", p / "b"), (b, p / "tmp2", p / "a")], None)
    b.path.rename(p / "tmp2")
    a.path.rename(p / "b")
    e.recover()
    assert (p / "a").read_bytes() == b"a" and (p / "b").read_bytes() == b"b"


def test_stale(env):
    _, _, m = env
    a = m("a")[0]
    a.path.write_bytes(b"changed")
    assert preview([a], [])[0].state == ERROR


def test_time_and_recursive(env):
    from datetime import datetime

    _, p, _ = env
    folder = p / "sub"
    folder.mkdir()
    f = folder / "image.jpg"
    f.touch()
    t = datetime(2022, 3, 4).timestamp()
    os.utime(f, (t, t))
    assert not scan([p])[0]
    files, _ = scan([p, f], True)
    assert len(files) == 1
    assert preview(files, [R("时间命名", fmt="%Y-%m-%d")])[0].name == "2022-03-04.jpg"
    assert preview(files, [R("时间命名", date=1)])[0].name == datetime.fromtimestamp(
        f.stat().st_birthtime
    ).strftime("%Y%m%d_%H%M%S.jpg")


def test_rollback_blocked_and_retry(env):
    e, p, m = env
    a, b = m("a", "b")

    def race(n, total):
        if n == 3:
            (p / "a").write_bytes(b"third party")
            (p / "y").write_bytes(b"unrelated target")

    with pytest.raises(RuntimeError, match="待恢复"):
        e.run([(a, "x"), (b, "y")], progress=race)
    assert (p / "a").read_bytes() == b"third party"
    assert (p / "y").read_bytes() == b"unrelated target"
    db = History(e.history.path)
    assert db.pending() and db.list()[0]["reason"]
    (p / "a").rename(p / "foreign")
    Engine(db).recover()
    assert not db.pending()
    assert (p / "foreign").read_bytes() == b"third party"
    assert (p / "a").read_bytes() == b"a"
    assert (p / "b").read_bytes() == b"b"
    assert not list(p.glob(".br-*.tmp"))


def test_undo_modified(env):
    e, p, m = env
    a = m("a")[0]
    e.run([(a, "b")])
    (p / "b").write_bytes(b"replaced content")
    with pytest.raises(RuntimeError, match="修改"):
        e.undo()
    assert (p / "b").read_bytes() == b"replaced content" and not (p / "a").exists()
