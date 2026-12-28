from dataclasses import replace

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QMenu,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from .rules import CASES, DATES, FORMATS, LABELS, MODES, SPACES, Rule
from .widgets import button, combo, label, layout


class Editor(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.rules = []
        box = layout(self, False, 14, 16)
        side = layout(None, True, 0, 5)
        side.setContentsMargins(0, 0, 0, 0)
        head = layout()
        head.addWidget(label("规则顺序", "heading"))
        head.addStretch()
        more = button("添加", None, "add", "quiet")
        menu = QMenu(more)
        for name in LABELS:
            menu.addAction(name, lambda checked=False, n=name: self.add(n))
        more.setMenu(menu)
        head.addWidget(more)
        side.addLayout(head)
        self.items = QListWidget()
        self.items.setFixedWidth(200)
        self.items.setMinimumHeight(80)
        self.items.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Ignored)
        self.items.currentRowChanged.connect(self.show_rule)
        side.addWidget(self.items, 1)
        tools = layout(gap=2)
        self.up = button("", lambda: self.move_rule(-1), "up", "quiet")
        self.down = button("", lambda: self.move_rule(1), "down", "quiet")
        self.remove = button("移除规则", self.remove_rule, "delete", "quiet")
        for w, tip in zip(
            (self.up, self.down, self.remove), ("上移", "下移", "移除选中规则")
        ):
            w.setToolTip(tip)
            w.setAccessibleName(tip)
            tools.addWidget(w)
        side.addLayout(tools)
        box.addLayout(side)
        line = label("", "line")
        line.setFixedWidth(1)
        box.addWidget(line)
        self.space = layout(None, True, 0, 6)
        box.addLayout(self.space, 1)
        self.setMinimumHeight(232)
        self.setMaximumHeight(255)
        self.add(LABELS[0])

    def add(self, name):
        self.rules.append(Rule(name, width=1 if name == "按位置删除" else 3))
        self.rebuild(len(self.rules) - 1)

    def remove_rule(self):
        i = self.items.currentRow()
        if i >= 0:
            self.rules.pop(i)
            self.rebuild(min(i, len(self.rules) - 1))

    def move_rule(self, delta):
        i = self.items.currentRow()
        if 0 <= i + delta < len(self.rules):
            self.rules.insert(i + delta, self.rules.pop(i))
            self.rebuild(i + delta)

    def rebuild(self, i):
        self.items.blockSignals(True)
        self.items.clear()
        self.items.addItems(
            [f"{n:02}    {r.kind}" for n, r in enumerate(self.rules, 1)]
        )
        self.items.setCurrentRow(i)
        self.items.blockSignals(False)
        self.show_rule(i)
        self.changed.emit()

    def edit(self, field, value):
        i = self.items.currentRow()
        if i >= 0:
            self.rules[i] = replace(self.rules[i], **{field: value})
            self.changed.emit()

    def show_rule(self, i):
        self.up.setEnabled(i > 0)
        self.down.setEnabled(0 <= i < len(self.rules) - 1)
        self.remove.setEnabled(i >= 0)
        if self.space.count():
            old = self.space.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        area = QWidget()
        self.space.addWidget(area)
        content = layout(area, True, 0, 5)
        if i < 0:
            content.addWidget(label("点击左侧“添加”，选择第一条规则。", "muted"))
            return
        r = self.rules[i]
        top = layout()
        top.addWidget(label("规则类型", "heading"))
        kind = combo(LABELS, LABELS.index(r.kind))
        kind.setObjectName("kind")
        kind.setAccessibleName("规则类型")
        kind.currentTextChanged.connect(self.replace_kind)
        top.addWidget(kind)
        top.addStretch()
        top.addWidget(label(f"第 {i + 1} 步  /  共 {len(self.rules)} 步", "muted"))
        content.addLayout(top)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        content.addLayout(grid)
        fields = []

        def field(title, key, options=None, placeholder=""):

            value = getattr(r, key)
            if key == "fmt":
                w = combo(options)
                w.setEditable(True)
                w.setInsertPolicy(QComboBox.NoInsert)
                w.setCompleter(None)
                w.lineEdit().setMaxLength(255)
                w.setEditText(value)
                w.setToolTip(
                    "可直接输入格式。%Y 年、%m 月、%d 日、%H 时、%M 分、%S 秒。"
                )
                signal = w.currentTextChanged
            elif options and isinstance(options[0], str):
                w = combo(options, value)
                signal = w.currentIndexChanged
            elif options:
                w = QSpinBox()
                w.setRange(*options)
                w.setValue(value)
                signal = w.valueChanged
            else:
                w = QLineEdit(value)
                w.setPlaceholderText(placeholder)
                w.setMaxLength(255)
                signal = w.textChanged
            w.setObjectName(key)
            w.setAccessibleName(title)
            w.setMinimumWidth(70)
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            signal.connect(lambda val: self.edit(key, val))
            fields.append((label(title, "muted"), w))

        note = "只处理主文件名，保留最后一个扩展名。"
        match r.kind:
            case "正则替换":
                field("正则表达式", "text", placeholder=r"例如 ^(.+)_(\d+)$")
                field("替换为", "other", placeholder=r"例如 $2-$1，留空即删除")
                note = r"引用分组用 $1、\1 或 \g<名称>。只处理主文件名。"
            case "替换文字":
                field("查找内容", "text", placeholder="输入要替换的文字")
                field("替换为", "other", placeholder="留空即删除")
            case "插入文字" | "按位置删除":
                field("起始位置", "start", (1, 999))
                if r.kind == "插入文字":
                    field("插入内容", "text")
                else:
                    field("字符数", "width", (1, 999))
                note = "从第 1 个字符开始计数，插入位置在该字符之前。"
            case "连续编号" | "时间命名":
                if r.kind == "连续编号":
                    field("起始值", "start", (0, 999999999))
                    field("递增值", "step", (-999999, 999999))
                    field("补零位数", "width", (1, 20))
                else:
                    field("时间来源", "date", DATES)
                    field("时间格式（可编辑）", "fmt", FORMATS)
                field("组合方式", "mode", MODES)
                field("前置文字", "text", placeholder="可选")
                field("后置文字", "other", placeholder="可选")
                note = (
                    "同名自动加序号。无 EXIF 拍摄时间时使用修改时间。"
                    if r.kind == "时间命名"
                    else ""
                )
            case "大小写转换":
                field("转换方式", "mode", CASES)
            case "整理空格":
                field("整理方式", "mode", SPACES)
                field("替换空格时使用", "text", placeholder="例如 _")
            case "修改扩展名":
                field("新扩展名", "text", placeholder="例如 jpg，留空移除扩展名")
                note = "仅更改名称，不转换文件格式。"
            case _:
                field("文字内容", "text", placeholder="请输入文字")
        columns = min(3, len(fields))
        for j, (caption, widget) in enumerate(fields):
            row, col = divmod(j, columns)
            grid.addWidget(caption, row * 2, col)
            grid.addWidget(widget, row * 2 + 1, col)
            grid.setColumnStretch(col, 1)
        if note:
            content.addWidget(label(note, "muted"))
        content.addStretch()

    def replace_kind(self, name):
        i = self.items.currentRow()
        self.rules[i] = Rule(name, width=1 if name == "按位置删除" else 3)
        self.rebuild(i)
