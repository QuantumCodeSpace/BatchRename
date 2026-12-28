"""Run standalone on Windows after build. Use real UI Automation against a private copy."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from pywinauto import Desktop

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from batchrename import VERSION
from batchrename.presets import Preset, PresetStore
from batchrename.rules import EXIF, Rule


def wait(check):
    end = time.monotonic() + 15
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.15)
    raise AssertionError("Timed out waiting for " + str(check))


def prepare_photos(tmp, app):
    source = [tmp / f"旅行照片{i}.jpg" for i in range(3)]
    dest = [
        tmp / n
        for n in (
            "060708_20000405.jpg",
            "060708_20000405_001.jpg",
            "121314_20231011.jpg",
        )
    ]
    stamp = datetime(2023, 10, 11, 12, 13, 14).timestamp()
    for i, p in enumerate(source):
        exif = Image.Exif()
        if i != 2:
            exif[34665] = {36867: "2000:04:05 06:07:08"}
        Image.new("RGB", (4, 4), (i * 80, 40, 50)).save(p, exif=exif)
        os.utime(p, (stamp, stamp))
    preset = Preset(
        (
            Rule("时间命名", date=EXIF, fmt="yyyyMMdd-HHmmss"),
            Rule("正则替换", r"^(\d+)-(\d+)$", "$2_$1"),
        )
    )
    PresetStore(app / "data" / "presets.json").save("相册测试", preset)
    return source, dest


def smoke(tmp, photos=False, archive=False):
    if archive:
        with ZipFile(ROOT / "release" / f"BatchRename-{VERSION}-win-x64.zip") as z:
            z.extractall(tmp)
        app = tmp / "BatchRename"
    else:
        app = shutil.copytree(ROOT / "dist" / VERSION / "BatchRename", tmp / "app")
    assert not (app / "data").exists()
    if photos:
        source, dest = prepare_photos(tmp, app)
    else:
        source = [tmp / "原图 1.txt", tmp / "原图 2.txt"]
        dest = [tmp / "旅行 1.txt", tmp / "旅行 2.txt"]
        for i, p in enumerate(source):
            p.write_bytes(bytes([i, 10, 42]))
    content = [p.read_bytes() for p in source]
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 4
    proc = subprocess.Popen(
        [str(app / "BatchRename.exe"), *map(str, source)], startupinfo=startup, cwd=tmp
    )
    desktop = Desktop(backend="uia")
    win = None
    try:

        def get_window(title):
            return next(
                (
                    w
                    for w in desktop.windows(process=proc.pid)
                    if w.window_text() == title
                ),
                None,
            )

        win = wait(lambda: get_window("BatchRename"))
        time.sleep(0.9)

        def button(window, title):
            return next(
                (
                    b
                    for b in window.descendants(control_type="Button")
                    if b.window_text().strip() == title
                ),
                None,
            )

        def click(title, confirm):
            b = wait(lambda: button(win, title))
            wait(b.is_enabled)
            b.invoke()

            # Qt dialogs appear as child windows on some UI Automation backends.
            def confirm_button():
                dlg = get_window(confirm) or win
                return button(dlg, confirm)

            wait(confirm_button).invoke()

        print("Launched", win.window_text(), "EXIF" if photos else "text", flush=True)
        if photos:

            def menu_item(title):
                return next(
                    (
                        m
                        for w in desktop.windows(process=proc.pid)
                        for m in w.descendants(control_type="MenuItem")
                        if m.window_text() == title
                    ),
                    None,
                )

            wait(lambda: button(win, "规则预设")).invoke()
            submenu = wait(lambda: menu_item("加载预设"))
            submenu.iface_expand_collapse.Expand()
            wait(lambda: menu_item("相册测试")).invoke()
        else:
            edits = win.descendants(control_type="Edit")
            assert len(edits) >= 2

        def preview_ready():
            if not photos:
                for field, value in zip(edits, ("原图", "旅行", "")):
                    if field.window_text() != value:
                        field.iface_value.SetValue(value)
                        return False
            texts = {c.window_text() for c in win.descendants()}
            return all(p.name in texts for p in dest)

        wait(preview_ready)
        assert all(p.exists() for p in source)
        print(
            "Preview",
            [
                c.window_text()
                for c in win.descendants()
                if c.window_text() in {p.name for p in dest}
                or "预计" in c.window_text()
            ],
            flush=True,
        )
        shown = {c.window_text() for c in win.descendants()}
        assert all(p.name in shown for p in dest)
        if photos:
            assert any("1 项无有效拍摄时间" in t for t in shown)
        click("执行重命名", "确认重命名")
        wait(lambda: all(p.exists() for p in dest))
        assert all(not p.exists() for p in source)
        assert [p.read_bytes() for p in dest] == content
        print("Rename PASS", flush=True)
        click("撤销上一次", "确认撤销")
        wait(lambda: all(p.exists() for p in source))
        assert all(not p.exists() for p in dest)
        assert [p.read_bytes() for p in source] == content
        time.sleep(0.6)
        win.close()
        assert proc.wait(timeout=5) == 0
        print("Undo, contents and clean shutdown PASS")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--zip", action="store_true", help="Test a fresh portable archive extraction"
    )
    args = parser.parse_args()
    (ROOT / ".tmp").mkdir(exist_ok=True)
    for photos in (False, True):
        with tempfile.TemporaryDirectory(dir=ROOT / ".tmp") as folder:
            smoke(Path(folder), photos, args.zip)
