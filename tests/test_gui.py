import time

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QComboBox, QInputDialog, QLineEdit

from batchrename.rules import LABELS
from batchrename.window import Window


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    return app


@pytest.fixture
def win(tmp_path, app):
    w = Window(tmp_path / "data")
    w.show()
    app.processEvents()
    yield w
    w.close()
    app.processEvents()


def wait(w):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)
        if not w.busy and w.ready:
            return
    raise AssertionError(
        (
            w.summary.text(),
            w.busy,
            w.calculating,
            w.revision,
            w.pool.activeThreadCount(),
        )
    )


def reply(text):
    def click():
        dialog = QApplication.activeModalWidget()
        if dialog:
            for button in dialog.buttons():
                if button.text() == text:
                    button.click()
                    return
            dialog.reject()

    QTimer.singleShot(80, click)


def test_drag_execute_undo(win, tmp_path):
    w = win
    paths = [tmp_path / f"图片{i}.jpg" for i in (10, 2, 1)]
    for p in paths:
        p.write_bytes(p.name.encode())
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    event = QDragEnterEvent(
        QPointF(20, 30), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier
    )
    QApplication.sendEvent(w, event)
    assert event.isAccepted()
    drop = QDropEvent(
        QPointF(20, 30), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier
    )
    QApplication.sendEvent(w, drop)
    wait(w)
    assert w.same == 3
    w.editor.findChild(QComboBox, "kind").setCurrentText("连续编号")
    QApplication.processEvents()
    w.editor.space.itemAt(0).widget().findChild(QLineEdit, "text").setText("旅行照片_")
    w.order.setCurrentIndex(1)
    wait(w)
    assert w.model.rows[0].name == "旅行照片_001.jpg"
    assert w.run.isEnabled()
    w.search.setText("图片1.")
    assert w.proxy.rowCount() == 1
    reply("取消")
    w.run.click()
    assert all(p.exists() for p in paths)
    reply("确认重命名")
    w.run.click()
    wait(w)
    assert (tmp_path / "旅行照片_001.jpg").read_bytes() == paths[-1].name.encode()
    assert not any(p.exists() for p in paths)
    assert w.same == 3 and w.undo.isEnabled()
    w.nav[1].click()
    assert "旅行照片" in w.details.toPlainText()
    reply("确认撤销")
    w.undo_history.click()
    wait(w)
    assert all(p.read_bytes() == p.name.encode() for p in paths)
    assert not w.undo.isEnabled()


def test_import_filter_clear(win, tmp_path):
    w = win
    paths = [tmp_path / n for n in ("a", "b", "c")]
    for p in paths:
        p.touch()
    w.import_paths(paths)
    wait(w)
    w.editor.findChild(QLineEdit, "text").setText("a")
    w.editor.findChild(QLineEdit, "other").setText("b")
    wait(w)
    assert w.bad == 1 and not w.run.isEnabled()
    w.filter.setCurrentIndex(2)
    assert w.proxy.rowCount() == 1
    w.view.selectRow(0)
    w.remove.click()
    wait(w)
    assert len(w.sources) == 2
    w.clear.click()
    wait(w)
    assert not w.sources and all(p.exists() for p in paths)


def test_layout_and_order(win, app):
    w = win
    w.resize(965, 660)
    w.theme.setCurrentIndex(1)
    assert app.property("dark")
    for kind in LABELS:
        w.editor.replace_kind(kind)
        app.processEvents()
        assert w.editor.height() >= w.editor.minimumSizeHint().height()
        assert w.editor.width() >= w.editor.minimumSizeHint().width()
    w.editor.add("添加前缀")
    w.editor.up.click()
    assert w.editor.rules[0].kind == "添加前缀"
    w.editor.remove.click()
    assert w.editor.rules[0].kind == "整理空格"
    w.theme.setCurrentIndex(0)
    assert not app.property("dark")


def test_latest_revision(win, tmp_path):
    w = win
    paths = [tmp_path / f"{i}.txt" for i in range(200)]
    for p in paths:
        p.touch()
    w.import_paths(paths)
    wait(w)
    w.editor.replace_kind("添加前缀")
    edit = w.editor.space.itemAt(0).widget().findChild(QLineEdit, "text")
    edit.setText("older")
    w.compute()
    for i in range(30):
        edit.setText(f"{i}_")
    wait(w)
    assert all(r.name.startswith("29_") for r in w.model.rows)


def test_live_regex_errors(win, tmp_path):
    w = win
    w.editor.replace_kind("正则替换")
    area = w.editor.space.itemAt(0).widget()
    pattern = area.findChild(QLineEdit, "text")
    replace = area.findChild(QLineEdit, "other")
    pattern.setText("(")
    assert "正则表达式无效" in w.summary.text() and not w.run.isEnabled()
    wait(w)
    assert "第 1 步" in w.summary.text()
    path = tmp_path / "图-23.jpg"
    path.touch()
    w.import_paths([path])
    wait(w)
    assert w.bad == 1 and not w.run.isEnabled()
    pattern.setText(r"(\w+)-(\d+)")
    replace.setText("$3")
    assert "分组引用" in w.summary.text()
    w.editor.add("添加前缀")
    wait(w)
    assert not w.run.isEnabled() and "第 1 步" in w.summary.text()
    w.editor.items.setCurrentRow(0)
    w.editor.space.itemAt(0).widget().findChild(QLineEdit, "other").setText(r"\2_$1")
    wait(w)
    assert w.run.isEnabled() and w.model.rows[0].name == "23_图.jpg"
    assert path.exists()


def test_editable_time_and_fallback(win, tmp_path):
    w = win
    w.resize(965, 660)
    w.editor.replace_kind("时间命名")
    area = w.editor.space.itemAt(0).widget()
    area.findChild(QComboBox, "date").setCurrentText("EXIF 拍摄时间")
    fmt = area.findChild(QComboBox, "fmt")
    assert fmt.isEditable()
    fmt.setEditText("%")
    assert "时间格式无效" in w.summary.text()
    files = [tmp_path / "a.jpg", tmp_path / "b.jpg"]
    for f in files:
        f.touch()
    w.import_paths(files)
    wait(w)
    assert not w.run.isEnabled()
    fmt.setEditText("相册_%Y")
    wait(w)
    assert "2 项" in w.info.text() and w.run.isEnabled()
    assert w.model.rows[1].name.endswith("_001.jpg")
    assert w.size().width() == 965
    reply("确认重命名")
    w.run.click()
    wait(w)
    assert w.same == 2
    reply("确认撤销")
    w.undo.click()
    wait(w)
    assert all(f.exists() for f in files)


def test_presets_ui_restart(win, tmp_path):
    w = win
    w.editor.replace_kind("时间命名")
    w.editor.edit("date", 2)
    w.editor.edit("fmt", "照片_%Y-%m")
    w.editor.add("正则替换")
    w.editor.edit("text", r"(\d+)")
    w.editor.edit("other", "$1_")
    w.order.setCurrentIndex(2)
    expected = w.editor.rules.copy()

    def type_name():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, QInputDialog):
            dialog.setTextValue("  旅行  ")
            dialog.accept()

    w.fill_presets()
    QTimer.singleShot(50, type_name)
    w.save_action.trigger()
    assert w.presets.path.is_file()
    w.close()
    reopened = Window(tmp_path / "data")
    try:
        reopened.show()
        reopened.fill_presets()
        assert reopened.load_menu.actions()[0].text() == "旅行"
        reopened.load_menu.actions()[0].trigger()
        wait(reopened)
        assert reopened.editor.rules == expected and reopened.order.currentIndex() == 2
        area = reopened.editor.space.itemAt(0).widget()
        assert area.findChild(QComboBox, "fmt").currentText() == "照片_%Y-%m"
        reopened.editor.edit("text", "新")
        QTimer.singleShot(50, type_name)
        QTimer.singleShot(130, lambda: reply("取消"))
        reopened.save_action.trigger()
        assert list(reopened.presets.read()["旅行"].rules) == expected
        reply("删除预设")
        reopened.delete_menu.actions()[0].trigger()
        reopened.fill_presets()
        assert not reopened.load_menu.isEnabled() and not reopened.presets.read()
        assert reopened.editor.rules[0].text == "新"
    finally:
        reopened.close()
