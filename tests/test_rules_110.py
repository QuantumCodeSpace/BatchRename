import json
import os
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from batchrename.engine import Engine
from batchrename.files import Source, scan
from batchrename.history import History
from batchrename.presets import Preset, PresetStore
from batchrename.preview import BAD, FALLBACK, OK, SAME, preview
from batchrename.rules import EXIF, Rule, rule_error


def make(path, content=b"test"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    stamp = datetime(2023, 4, 5, 6, 7, 8).timestamp()
    os.utime(path, (stamp, stamp))
    return Source.read(path)


@pytest.mark.parametrize(
    "template", [r"\2-\1", "$2-$1", r"\g<id>-\g<place>", "${id}-${place}"]
)
def test_regex_groups(tmp_path, template):
    f = make(tmp_path / "西湖_13.raw.JPG")
    rules = [
        Rule("正则替换", r"^(?P<place>.+)_(?P<id>\d+)", template),
        Rule("添加前缀", "图_"),
    ]
    row = preview([f], rules)[0]
    assert row.name == "图_13-西湖.raw.JPG" and row.state == OK
    assert f.path.exists()


@pytest.mark.parametrize(
    "find, template",
    [
        ("(", ""),
        ("[z-a]", ""),
        ("a{9999999999999999}", ""),
        (r"\d+", r"\1"),
        ("(.)", "$2"),
        ("(.)", r"\g<missing>"),
        ("x", "\\"),
    ],
)
def test_invalid_regex(tmp_path, find, template):
    rules = [Rule("添加前缀", "a"), Rule("正则替换", find, template)]
    assert "第 2 步" in rule_error(rules)
    f = make(tmp_path / "原名.jpg")
    rows = preview([f], rules)
    assert rows[0].state == BAD and "无效" in rows[0].detail
    with pytest.raises(ValueError, match="预览"):
        Engine(History(tmp_path / "data.db")).execute(rows)
    assert f.path.exists()


def test_regex_literal_and_delete(tmp_path):
    f = make(tmp_path / "a1.b2.txt")
    assert preview([f], [Rule("替换文字", ".", "$1")])[0].name == "a1$1b2.txt"
    assert preview([f], [Rule("正则替换", r"\d")])[0].name == "a.b.txt"
    assert preview([f], [Rule("正则替换", r"\d", "$$$0")])[0].name == "a$1.b$2.txt"
    assert preview([f], [Rule("正则替换")])[0].state == SAME


@pytest.mark.parametrize(
    "fmt, expected",
    [
        ("年月日_时分秒", "20230405_060708"),
        ("yyyy-MM-dd_HHmmss", "2023-04-05_060708"),
        ("%Y年%m月%d日_%H时%M分%S秒", "2023年04月05日_06时07分08秒"),
        ("照片%%_%y_%j", "照片%_23_095"),
    ],
)
def test_custom_format(tmp_path, fmt, expected):
    f = make(tmp_path / "原始.txt")
    assert preview([f], [Rule("时间命名", fmt=fmt)])[0].name == expected + ".txt"
    created = datetime.fromtimestamp(f.path.stat().st_birthtime)
    assert preview([f], [Rule("时间命名", fmt="%Y%m%d-%H%M", date=1)])[
        0
    ].name == created.strftime("%Y%m%d-%H%M.txt")


@pytest.mark.parametrize("fmt", ["", "%", "%Q", "%%Y", "%Y/%m/%d", "%H:%M"])
def test_bad_date(tmp_path, fmt):
    f = make(tmp_path / "原始.txt")
    assert preview([f], [Rule("时间命名", fmt=fmt)])[0].state == BAD


def test_number_after_chain_and_undo(tmp_path):
    folder = tmp_path / "照片"
    files = [make(folder / n, n.encode()) for n in ("图2.JPG", "图12.png", "图1.jpg")]
    files.append(make(folder / "子目录" / "a.jpg"))
    occupied = make(folder / "图2023.jpg", b"external")
    (folder / "图2023_002.jpg").mkdir()
    rules = [Rule("时间命名", "图", fmt="%Y"), Rule("修改扩展名", "jpg")]
    rows = preview(files, rules, 2)
    assert [r.name for r in rows] == [
        "图2023_001.jpg",
        "图2023_003.jpg",
        "图2023_004.jpg",
        "图2023.jpg",
    ]
    assert rows[0].source.path.name == "图12.png"
    engine = Engine(History(tmp_path / "history.db"))
    engine.execute(rows)
    assert rows[0].target.read_bytes() == "图12.png".encode()
    assert occupied.path.read_bytes() == b"external"
    current = scan([r.target for r in rows])[0]
    assert all(r.state == SAME for r in preview(current, rules, 2))
    engine.undo()
    assert all(f.path.exists() for f in files)


def test_keep_distinct_targets(tmp_path):
    files = [
        make(tmp_path / n) for n in ("a.jpg", "b.JPG", "c.png", "2023.jpg", "d_001.jpg")
    ]
    rules = [
        Rule("时间命名", fmt="%Y", mode=2),
        Rule("正则替换", "^2023(?:2023|[a-d])", "2023"),
    ]
    rows = preview(files, rules)
    assert [r.name for r in rows] == [
        "2023_002.jpg",
        "2023_003.JPG",
        "2023.png",
        "2023.jpg",
        "2023_001.jpg",
    ]
    assert rows[3].state == SAME


@pytest.mark.parametrize("kind", ["JPEG", "TIFF", "PNG", "WEBP"])
@pytest.mark.parametrize("nested", [True, False])
def test_camera_date(tmp_path, kind, nested):
    exif = Image.Exif()
    value = "2020:02:29 23:58:09"
    if nested:
        exif[34665] = {36867: value}
    else:
        exif[36867] = value
    path = tmp_path / ("照片." + kind.lower())
    Image.new("RGB", (4, 4)).save(path, kind, exif=exif.tobytes())
    content = path.read_bytes()
    f = make(path, content)
    rows = preview([f], [Rule("时间命名", date=EXIF)])
    assert rows[0].name == "20200229_235809" + path.suffix
    assert rows[0].state == OK and not rows[0].detail
    e = Engine(History(tmp_path / "history.db"))
    e.execute(rows)
    assert rows[0].target.read_bytes() == content
    e.undo()
    assert path.read_bytes() == content


def test_camera_fallback(tmp_path):
    files = [
        make(tmp_path / "非图片.txt"),
        make(tmp_path / "损坏.jpg", b"\xff\xd8\xff"),
    ]
    for i, value in enumerate((None, "0000:00:00 00:00:00", "2021:02:29 12:00:00")):
        path = tmp_path / f"照片{i}.jpg"
        exif = Image.Exif()
        if value:
            exif[36867] = value
        Image.new("RGB", (4, 4)).save(path, exif=exif)
        files.append(make(path, path.read_bytes()))
    rows = preview(files, [Rule("时间命名", date=EXIF)])
    assert all(
        r.name.startswith("20230405_060708") and r.detail == FALLBACK for r in rows
    )
    assert rows[-1].name == "20230405_060708_003.jpg"


def test_presets_restart_and_delete(tmp_path):
    path = tmp_path / "data" / "presets.json"
    store = PresetStore(path)
    preset = Preset(
        (
            Rule("时间命名", fmt="%y年%m", date=EXIF),
            Rule("正则替换", r"(\d+)", "$1_"),
            Rule("连续编号", "前", "后", start=50, step=-2, width=5, mode=1),
        ),
        2,
    )
    store.save("旅行 & 相册", preset)
    store.save("编号", Preset((Rule("连续编号"),)))
    store = PresetStore(path)
    assert store.read()["旅行 & 相册"] == preset
    assert "旅行" in path.read_text(encoding="utf-8")
    store.save("编号", preset)
    store.delete("旅行 & 相册")
    assert PresetStore(path).read() == {"编号": preset}


@pytest.mark.parametrize(
    "content", ["{", "null", '{"version":2}', '{"version":1,"presets":{"a":{}}}']
)
def test_invalid_json_preserved(tmp_path, content):
    path = tmp_path / "presets.json"
    path.write_text(content, encoding="utf-8")
    store = PresetStore(path)
    with pytest.raises(ValueError):
        store.save("新", Preset((Rule("添加后缀"),)))
    assert path.read_text(encoding="utf-8") == content


def test_invalid_rule_and_write_failure(tmp_path, monkeypatch):
    store = PresetStore(tmp_path / "presets.json")
    old = Preset((Rule("添加前缀", "样片"),))
    store.save("保留", old)
    for r in (
        Rule("大小写转换", mode=99),
        Rule("正则替换", "["),
        Rule("时间命名", date=9),
        Rule("其他"),
    ):
        with pytest.raises(ValueError):
            store.save("无效", Preset((r,)))
    with pytest.raises(ValueError):
        store.save("   ", old)

    def fail(*args):
        raise PermissionError

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(PermissionError):
        store.delete("保留")
    assert store.read() == {"保留": old}
    assert list(tmp_path.iterdir()) == [store.path]
    assert json.loads(store.path.read_text(encoding="utf-8"))["version"] == 1
