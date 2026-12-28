from PySide6.QtCore import (
    QAbstractTableModel,
    QSize,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .preview import OK, SAME
from .rules import natural
from .style import icon


def layout(parent=None, vertical=False, margin=0, gap=10):
    box = (QVBoxLayout if vertical else QHBoxLayout)(parent)
    box.setContentsMargins(margin, margin, margin, margin)
    box.setSpacing(gap)
    return box


def block(name="card", vertical=True, margin=16, gap=10):
    w = QWidget()
    w.setObjectName(name)
    return w, layout(w, vertical, margin, gap)


def label(text, name=""):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(name)
    return w


def button(text, fn=None, image="", name=""):
    w = QPushButton(text)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.setObjectName(name)
    if image:
        w.setIcon(icon(image, "#ffffff" if name == "primary" else "#5485da"))
        w.setIconSize(QSize(18, 18))
    if fn:
        w.clicked.connect(fn)
    return w


def combo(items, index=0):
    w = QComboBox()
    w.addItems(items)
    w.setCurrentIndex(index)
    return w


def table():
    w = QTableView()
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.setShowGrid(False)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(39)
    w.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    w.setWordWrap(False)
    return w


class Model(QAbstractTableModel):
    headers = ("原文件名", "新文件名", "状态", "所在文件夹")

    def __init__(self):
        super().__init__()
        self.rows = []

    def assign(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent=None):
        return len(self.headers)

    def headerData(self, section, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = self.rows[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            return (r.source.path.name, r.name, r.state, str(r.source.path.parent))[col]
        if role == Qt.ToolTipRole:
            return f"{r.source.path}\n→ {r.name}\n{r.detail or r.state}"
        if role == Qt.ForegroundRole and col in (1, 2):
            dark = QApplication.instance().property("dark")
            if r.state == SAME:
                return QColor("#8b98aa")
            if r.state != OK:
                return QColor("#ff9287" if dark else "#c0392b")
            if col == 1:
                return QColor("#89baff" if dark else "#185cc8")
            return QColor("#5cdbb1" if dark else "#087956")


class Filter(QSortFilterProxyModel):
    needle = ""
    mode = 0

    def filterAcceptsRow(self, i, parent):
        r = self.sourceModel().rows[i]
        if not (True, r.state == OK, r.state not in (OK, SAME), r.state == SAME)[
            self.mode
        ]:
            return False
        return (
            not self.needle
            or self.needle
            in (str(r.source.path) + " " + r.name + " " + r.detail).casefold()
        )

    def lessThan(self, a, b):
        return natural(a.data()) < natural(b.data())
