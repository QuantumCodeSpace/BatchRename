import logging
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import (
    QIcon,
    QKeySequence,
    QPixmap,
    QShortcut,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QSizePolicy,
    QStackedWidget,
    QWidget,
)

from . import VERSION
from .editor import Editor
from .engine import Engine
from .files import key, scan
from .history import History
from .jobs import Job
from .presets import Preset, PresetStore
from .preview import FALLBACK, OK, ORDERS, SAME, preview
from .rules import rule_error
from .style import apply_theme, icon
from .widgets import Filter, Model, block, button, combo, label, layout, table

ASSETS = Path(__file__).resolve().parent.parent / "assets"


class Window(QMainWindow):
    def __init__(self, data, protected=()):
        super().__init__()
        self.setWindowTitle("BatchRename")
        self.setWindowIcon(QIcon(str(ASSETS / "BatchRename.ico")))
        self.setAcceptDrops(True)
        self.resize(1180, 830)
        self.setMinimumSize(965, 660)
        self.history = History(data / "history.sqlite3")
        self.presets = PresetStore(data / "presets.json")
        self.rule_issue = ""
        self.engine = Engine(self.history, [data, *protected])
        self.sources = []
        self.busy = False
        self.ready = False
        self.revision = 0
        self.pending_preview = None
        self.calculating = False
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.compute)
        central = QWidget()
        self.setCentralWidget(central)
        outer = layout(central, gap=0)
        side, nav = block("sidebar", margin=12, gap=7)
        side.setFixedWidth(186)
        outer.addWidget(side)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)
        logo = layout(gap=6)
        logo.setContentsMargins(4, 12, 0, 26)
        logo.addWidget(self.logo(32))
        logo.addWidget(label("BatchRename", "brand"))
        logo.addStretch()
        nav.addLayout(logo)
        self.nav = []
        for i, (text, image) in enumerate(
            zip(
                ("文件重命名", "操作历史", "设置", "关于软件"),
                ("rename", "history", "settings", "about"),
            )
        ):
            if i == 2:
                nav.addStretch()
            b = button(
                "   " + text, lambda checked=False, n=i: self.switch(n), image, "nav"
            )
            b.setCheckable(True)
            b.setAccessibleName(text)
            self.nav.append(b)
            nav.addWidget(b)
        self.main_page()
        self.history_page()
        self.settings_page()
        self.about_page()
        self.switch(0)
        self.change_theme()
        self.refresh_history()
        self.show_rows([])
        self.update_actions()

    def logo(self, size):
        w = label("")
        w.setPixmap(
            QPixmap(str(ASSETS / "mark.png")).scaled(
                size * 2, size * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        )
        w.setFixedSize(size, size)
        w.setScaledContents(True)
        return w

    def page(self, title):
        page = QWidget()
        box = layout(page, True, 22, 14)
        self.pages.addWidget(page)
        head = layout()
        head.addWidget(label(title, "title"))
        head.addStretch()
        box.addLayout(head)
        return box, head

    def switch(self, n):
        self.pages.setCurrentIndex(n)
        for i, b in enumerate(self.nav):
            b.setChecked(i == n)
        if n == 1 and not self.busy:
            self.refresh_history()

    def main_page(self):
        box, head = self.page("文件重命名")
        self.preset_button = button("规则预设")
        menu = QMenu(self.preset_button)
        self.save_action = menu.addAction("保存当前规则…", self.save_preset)
        self.load_menu = menu.addMenu("加载预设")
        self.delete_menu = menu.addMenu("删除预设")
        menu.aboutToShow.connect(self.fill_presets)
        self.preset_button.setMenu(menu)
        head.insertWidget(1, self.preset_button)
        self.recursive = QCheckBox("包含子文件夹")
        self.recursive.setChecked(self.history.setting("recursive") == "1")
        self.recursive.toggled.connect(
            lambda v: self.history.save("recursive", str(int(v)))
        )
        self.files = button("添加文件", self.choose_files, "file", "primary")
        self.folder = button("添加文件夹", self.choose_folder, "folder")
        for w in (self.recursive, self.folder, self.files):
            head.addWidget(w)
        self.editor = Editor()
        self.editor.changed.connect(self.schedule)
        box.addWidget(self.editor)
        card, body = block(margin=14, gap=8)
        box.addWidget(card, 1)
        bar = layout(gap=7)
        bar.addWidget(label("文件预览", "heading"))
        self.count = label("", "accent")
        bar.addWidget(self.count)
        bar.addStretch()
        self.order = combo(ORDERS)
        self.order.setAccessibleName("编号顺序")
        self.order.setToolTip("控制规则与编号的执行顺序，表头排序仅改变显示")
        self.order.currentIndexChanged.connect(self.schedule)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索文件或路径")
        self.search.setMaximumWidth(165)
        self.search.setMinimumWidth(95)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_rows)
        self.filter = combo(("全部状态", "待修改", "有问题", "无变化"))
        self.filter.currentIndexChanged.connect(self.filter_rows)
        for w in (self.order, self.search, self.filter):
            bar.addWidget(w)
        body.addLayout(bar)
        self.model = Model()
        self.proxy = Filter()
        self.proxy.setSourceModel(self.model)
        self.view = table()
        self.view.setModel(self.proxy)
        self.view.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.view.setColumnWidth(2, 112)
        self.view.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)
        self.view.horizontalHeader().setSortIndicatorClearable(True)
        self.view.setSortingEnabled(True)
        self.view.selectionModel().selectionChanged.connect(self.update_actions)
        self.center = QStackedWidget()
        self.center.setMinimumHeight(74)
        self.center.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.center.addWidget(self.view)
        empty, eb = block("empty", margin=0, gap=6)
        eb.addStretch()
        drop = label("")
        drop.setPixmap(icon("drop").pixmap(QSize(40, 40)))
        eb.addWidget(drop, 0, Qt.AlignCenter)
        eb.addWidget(label("拖放文件或文件夹到这里", "heading"), 0, Qt.AlignCenter)
        eb.addWidget(
            label("也可以使用右上角的添加按钮。预览不会改动文件。", "muted"),
            0,
            Qt.AlignCenter,
        )
        eb.addStretch()
        self.center.addWidget(empty)
        body.addWidget(self.center, 1)
        actions = layout()
        self.info = label("", "muted")
        self.info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        actions.addWidget(self.info, 1)
        self.remove = button("移除选中", self.remove_files, "close", "quiet")
        self.clear = button("清空列表", self.clear_files, "delete", "quiet")
        actions.addWidget(self.remove)
        actions.addWidget(self.clear)
        body.addLayout(actions)
        self.shortcut = QShortcut(
            QKeySequence.Delete, self.view, activated=self.remove_files
        )
        self.shortcut.setContext(Qt.WidgetShortcut)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.hide()
        box.addWidget(self.progress)
        footer = layout()
        self.summary = label("", "heading")
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        footer.addWidget(self.summary, 1)
        self.undo = button("撤销上一次", self.ask_undo, "undo")
        self.run = button("执行重命名", self.ask_run, "go", "primary")
        footer.addWidget(self.undo)
        footer.addWidget(self.run)
        box.addLayout(footer)

    def fill_presets(self):
        self.load_menu.clear()
        self.delete_menu.clear()
        try:
            saved = self.presets.read()
        except (OSError, ValueError) as exc:
            saved = {}
            self.statusBar().showMessage(f"读取预设失败 · {exc}", 8000)
        self.save_action.setEnabled(bool(self.editor.rules) and not self.rule_issue)
        self.load_menu.setEnabled(bool(saved))
        self.delete_menu.setEnabled(bool(saved))
        for name, preset in saved.items():
            title = name.replace("&", "&&")
            self.load_menu.addAction(
                title, lambda checked=False, p=preset: self.load_preset(p)
            )
            self.delete_menu.addAction(
                title, lambda checked=False, n=name: self.delete_preset(n)
            )

    def save_preset(self):
        dialog = QInputDialog(self)
        dialog.setWindowTitle("保存规则预设")
        dialog.setLabelText("预设名称（最多 64 个字符）")
        dialog.setOkButtonText("保存")
        dialog.setCancelButtonText("取消")
        if not dialog.exec():
            return
        name = dialog.textValue().strip()
        try:
            if name in self.presets.read() and not self.confirm(
                "覆盖预设", f"已存在“{name}”，确定用当前规则覆盖吗？"
            ):
                return
            self.presets.save(
                name, Preset(tuple(self.editor.rules), self.order.currentIndex())
            )
        except (OSError, ValueError) as exc:
            self.alert("无法保存预设", str(exc))
            return
        self.statusBar().showMessage(f"已保存预设“{name}”", 3000)

    def load_preset(self, preset):
        self.order.setCurrentIndex(preset.order)
        self.editor.rules = list(preset.rules)
        self.editor.rebuild(0)

    def delete_preset(self, name):
        if self.confirm("删除预设", f"确定删除“{name}”吗？当前规则会保留。"):
            try:
                self.presets.delete(name)
            except (OSError, ValueError) as exc:
                self.alert("无法删除预设", str(exc))
                return
            self.statusBar().showMessage(f"已删除预设“{name}”", 3000)

    def history_page(self):
        box, head = self.page("操作历史")
        self.recover = button("恢复中断批次", self.ask_recover, "history")
        self.undo_history = button("撤销上一次", self.ask_undo, "undo", "primary")
        head.addWidget(self.recover)
        head.addWidget(self.undo_history)
        self.records = table()
        self.records.setSelectionMode(QAbstractItemView.SingleSelection)
        self.records_model = QStandardItemModel(self.records)
        self.records_model.setHorizontalHeaderLabels(
            ["批次", "时间", "操作", "文件数", "结果"]
        )
        self.records.setModel(self.records_model)
        self.records.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.records.setColumnWidth(1, 208)
        self.records.selectionModel().selectionChanged.connect(self.detail)
        card, body = block()
        body.addWidget(self.records)
        box.addWidget(card, 3)
        card, body = block()
        body.addWidget(label("操作详情", "heading"))
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        body.addWidget(self.details)
        box.addWidget(card, 2)

    def refresh_history(self):
        self.latest = self.history.latest()
        self.pending = self.history.pending()
        self.recover.setVisible(bool(self.pending))
        self.records_model.setRowCount(0)
        self.entries = self.history.list()
        for r in self.entries:
            action = f"撤销 #{r['parent']}" if r["parent"] else "重命名"
            self.records_model.appendRow(
                [
                    QStandardItem(str(v))
                    for v in (r["id"], r["time"], action, r["total"], r["status"])
                ]
            )
        if self.entries:
            self.records.selectRow(0)
        else:
            self.details.setPlainText("暂无记录。执行后可在这里查看文件路径和结果。")
        self.update_actions()

    def detail(self):
        selection = self.records.selectionModel().selectedRows()
        if not selection:
            return
        row = self.entries[selection[0].row()]
        record, plan = self.history.get(row["id"])
        lines = [record["reason"]] if record["reason"] else []
        for f, tmp, dst in plan:
            lines.append(f"{f.path}\n    → {dst.name}")
            if record["status"] == "待恢复":
                lines.append(f"    临时路径 {tmp}")
        self.details.setPlainText("\n".join(lines))

    def settings_page(self):
        box, _ = self.page("设置")
        card, body = block(margin=22, gap=16)
        body.addWidget(label("外观", "heading"))
        self.theme = combo(
            ("浅色", "深色", "跟随系统"), int(self.history.setting("theme", "0"))
        )
        self.theme.setMaximumWidth(240)
        self.theme.currentIndexChanged.connect(self.change_theme)
        QApplication.styleHints().colorSchemeChanged.connect(self.change_theme)
        body.addWidget(self.theme)
        body.addWidget(label("本地数据", "heading"))
        msg = label(
            f"历史记录、设置与规则预设都保存在程序旁的 data 目录。请保留该目录以便跨会话撤销。\n{self.history.path}\n{self.presets.path}",
            "muted",
        )
        msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        msg.setWordWrap(True)
        body.addWidget(msg)
        box.addWidget(card)
        box.addStretch()

    def change_theme(self):
        n = self.theme.currentIndex()
        self.history.save("theme", str(n))
        dark = n == 1 or (
            n == 2 and QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        )
        apply_theme(QApplication.instance(), dark)

    def about_page(self):
        box, _ = self.page("关于软件")
        card, body = block(margin=26, gap=14)
        body.addWidget(self.logo(68))
        body.addWidget(label(f"BatchRename   {VERSION}", "title"))
        for line in (
            "本地批量重命名工具   ·   Windows x64",
            "按顺序组合规则，检查预览后再执行。文件在原目录内改名，内容保持不变。",
            "撤销按批次从最近一次开始。外部修改、文件丢失或目标重名会阻止操作。",
            "离线运行   ·   Python / PySide6 / SQLite   ·   第三方许可见随附 licenses 目录",
        ):
            text = label(line, "muted")
            text.setWordWrap(True)
            body.addWidget(text)
        box.addWidget(card)
        box.addStretch()

    def choose_files(self):
        paths = QFileDialog.getOpenFileNames(self, "添加文件")[0]
        if paths:
            self.import_paths(paths)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "添加文件夹")
        if folder:
            self.import_paths([folder])

    def dragEnterEvent(self, event):
        if not self.busy and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.busy:
            return
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.switch(0)
            self.import_paths(paths)

    def import_paths(self, paths):
        recurse = self.recursive.isChecked()
        self.job("正在扫描文件…", lambda _: scan(paths, recurse), self.imported)

    def imported(self, result):
        found, errors = result
        merged = {key(f.path): f for f in self.sources}
        merged.update((key(f.path), f) for f in found)
        self.sources = list(merged.values())
        self.schedule()
        if errors:
            self.alert(f"跳过 {len(errors)} 项", "\n".join(errors[:12]))
        elif not found:
            self.alert("未发现文件", "文件夹为空，或需要勾选“包含子文件夹”。")

    def remove_files(self):
        if self.busy or not self.ready:
            return
        ids = {
            self.proxy.mapToSource(i).row()
            for i in self.view.selectionModel().selectedRows()
        }
        remove = {key(self.model.rows[i].source.path) for i in ids}
        self.sources = [s for s in self.sources if key(s.path) not in remove]
        self.schedule()

    def clear_files(self):
        self.sources = []
        self.search.clear()
        self.filter.setCurrentIndex(0)
        self.schedule()

    def schedule(self):
        self.revision += 1
        self.ready = False
        self.rule_issue = rule_error(self.editor.rules)
        style = "ruleError" if self.rule_issue else "heading"
        if style != self.summary.objectName():
            self.summary.setObjectName(style)
            self.summary.style().unpolish(self.summary)
            self.summary.style().polish(self.summary)
        self.summary.setToolTip(self.rule_issue)
        self.summary.setText("正在更新预览…")
        self.update_actions()
        self.timer.start(90)

    def compute(self):
        if self.busy or self.calculating:
            return
        rev = self.revision
        sources = self.sources.copy()
        rules = self.editor.rules.copy()
        order = self.order.currentIndex()
        self.calculating = True
        task = Job(lambda _: preview(sources, rules, order))
        self.pending_preview = task
        self.preview_revision = rev
        task.signals.result.connect(self.computed)
        task.signals.failed.connect(self.preview_error)
        self.pool.start(task)

    def computed(self, rows):
        self.calculating = False
        if self.busy:
            return
        if self.preview_revision != self.revision:
            self.timer.start(0)
            return
        self.show_rows(rows)

    def preview_error(self, msg):
        self.calculating = False
        if self.busy:
            return
        if self.preview_revision != self.revision:
            self.timer.start(0)
        else:
            self.summary.setText("预览失败")
            self.alert("预览失败", msg)

    def show_rows(self, rows):
        self.model.assign(rows)
        self.center.setCurrentIndex(0 if rows else 1)
        self.changed = sum(r.state == OK for r in rows)
        self.same = sum(r.state == SAME for r in rows)
        self.bad = len(rows) - self.same - self.changed
        self.fallbacks = sum(r.detail == FALLBACK for r in rows)
        self.ready = True
        self.filter_rows()
        self.update_actions()

    def filter_rows(self):
        self.proxy.needle = self.search.text().casefold()
        self.proxy.mode = self.filter.currentIndex()
        self.proxy.invalidate()
        self.count.setText(f"{self.proxy.rowCount()} / {len(self.model.rows)}")
        self.info.setText(
            f"{self.fallbacks} 项无有效拍摄时间，已用修改时间。筛选不改变执行范围。"
            if self.fallbacks
            else "表头排序仅影响显示，筛选不会缩小执行范围。"
            if self.model.rows
            else "尚未添加文件"
        )

    def update_actions(self):
        if not hasattr(self, "undo_history"):
            return
        free = not self.busy
        for w in (
            self.files,
            self.folder,
            self.editor,
            self.preset_button,
            self.recursive,
            self.order,
            self.recover,
        ):
            w.setEnabled(free)
        self.clear.setEnabled(free and bool(self.sources))
        self.remove.setEnabled(
            free and self.ready and bool(self.view.selectionModel().selectedRows())
        )
        self.run.setEnabled(
            free
            and self.ready
            and bool(self.changed)
            and not self.rule_issue
            and not self.bad
            and not self.pending
        )
        for w in (self.undo, self.undo_history):
            w.setEnabled(free and bool(self.latest) and not self.pending)
        if free and self.rule_issue:
            self.summary.setText(self.rule_issue)
        elif free and self.ready:
            self.summary.setText(
                "请先在操作历史中恢复中断批次"
                if self.pending
                else f"预计修改 {self.changed} 项     ·     无变化 {self.same}     ·     问题 {self.bad}"
            )

    def alert(self, title, msg):
        dlg = QMessageBox(QMessageBox.Warning, title, "", QMessageBox.Ok, self)
        dlg.setTextFormat(Qt.PlainText)
        dlg.setText(msg[:700])
        if len(msg) > 700:
            dlg.setDetailedText(msg)
        dlg.exec()

    def confirm(self, title, msg):
        dlg = QMessageBox(QMessageBox.Question, title, "", parent=self)
        dlg.setTextFormat(Qt.PlainText)
        dlg.setText(msg)
        yes = dlg.addButton(title, QMessageBox.AcceptRole)
        cancel = dlg.addButton("取消", QMessageBox.RejectRole)
        dlg.setDefaultButton(cancel)
        dlg.exec()
        return dlg.clickedButton() == yes

    def ask_run(self):
        rows = self.model.rows
        sample = [f"{r.source.path.name}  →  {r.name}" for r in rows if r.state == OK][
            :4
        ]
        msg = (
            f"将重命名 {self.changed} 个文件，跳过 {self.same} 个无变化文件。\n范围包括筛选隐藏的项目。不会覆盖已有文件。\n\n"
            + "\n".join(sample)
        )
        if self.confirm("确认重命名", msg):
            self.job(
                "正在重命名…", lambda cb: self.engine.execute(rows, cb), self.finished
            )

    def ask_undo(self):
        if not self.latest:
            return
        rec, plan = self.history.get(self.latest)
        msg = (
            f"将撤销批次 #{self.latest}，恢复 {rec['total']} 个文件的名称。\n\n"
            + "\n".join(f"{dst.name}  →  {f.path.name}" for f, _, dst in plan[:4])
        )
        if self.confirm("确认撤销", msg):
            self.job("正在撤销…", lambda cb: self.engine.undo(cb), self.finished)

    def ask_recover(self):
        if self.confirm(
            "恢复原名", f"检查并回滚中断的批次 #{self.pending}？目标被占用时不会覆盖。"
        ):
            self.job("正在恢复…", lambda _: self.engine.recover(), self.finished)

    def job(self, text, fn, callback):
        if self.busy:
            return
        self.busy = True
        self.ready = False
        self.revision += 1
        self.timer.stop()
        self.summary.setText(text)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.update_actions()
        self.callback = callback
        self.active = Job(fn)
        self.active.signals.progress.connect(self.progressed)
        self.active.signals.result.connect(self.succeeded)
        self.active.signals.failed.connect(self.failed)
        self.pool.start(self.active)

    def progressed(self, n, total):
        if n == total or n % max(1, total // 200) == 0:
            self.progress.setRange(0, total)
            self.progress.setValue(n)
            self.summary.setText(f"正在处理   {n} / {total}")

    def end_job(self):
        self.busy = False
        self.progress.hide()
        self.refresh_history()

    def failed(self, msg):
        self.end_job()
        self.schedule()
        self.alert("操作未完成", msg)

    def succeeded(self, result):
        self.end_job()
        self.callback(result)

    def finished(self, mapping):
        paths = [mapping.get(key(f.path), f.path) for f in self.sources]
        self.filter.setCurrentIndex(0)
        self.search.clear()
        self.job("正在刷新文件…", lambda _: scan(paths), self.refreshed)

    def refreshed(self, result):
        self.sources, errors = result
        self.schedule()
        self.info.setText("操作完成")
        if errors:
            logging.getLogger(__name__).warning("%s", errors)
        self.statusBar().showMessage("操作完成，详情已保存到操作历史。", 4500)

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            self.statusBar().showMessage("请等待当前操作完成后再关闭。", 3000)
            return
        self.timer.stop()
        self.pool.waitForDone()
        super().closeEvent(event)
