from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "file": "M6 2h8l5 5v6M14 2v6h5M6 2v19h6M18 15v7m-3.5-3.5h7",
    "folder": "M2 6q0-2 2-2h6l2 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2ZM2 10h20",
    "rename": "M12 4H5q-2 0-2 2v13q0 2 2 2h13q2 0 2-2v-6M8 16l1-4L19 2l3 3-10 10zM17 4l3 3",
    "history": "M3 5v5h5M3 10a9 9 0 1 1 1 7M12 7v6l4 2",
    "settings": "M9 3l1-1h4l1 3 3 1 2-1 2 4-2 2v3l2 2-2 4-3-1-2 1-1 2h-4l-1-2-3-1-2 1-2-4 2-2v-3L2 9l2-4 3 1 2-1zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0",
    "about": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v6m0-10v.4",
    "add": "M5 12h14M12 5v14",
    "up": "M5 15l7-7 7 7",
    "down": "M5 9l7 7 7-7",
    "close": "M6 6l12 12M6 18L18 6",
    "undo": "M9 5L3 11l6 6M4 11h10q7 0 7 8",
    "go": "M4 12h16M14 6l6 6-6 6",
    "drop": "M4 14v5q0 2 2 2h12q2 0 2-2v-5M12 3v13m-5-5 5 5 5-5",
    "delete": "M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
}


def icon(name, color="#4874d5"):
    pix = QPixmap(96, 96)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="{PATHS[name]}"/></svg>'
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(pix)


def apply_theme(app, dark):
    if dark:
        bg, card, fg, muted, line, tint, accent, hover, side = (
            "#17191f",
            "#222630",
            "#f1f4ff",
            "#acb7cb",
            "#383e4b",
            "#223b64",
            "#87b5ff",
            "#303743",
            "#1b1f27",
        )
    else:
        bg, card, fg, muted, line, tint, accent, hover, side = (
            "#f5f7fb",
            "#ffffff",
            "#19263d",
            "#62718a",
            "#dfe5ee",
            "#e5efff",
            "#165ac9",
            "#f0f4fa",
            "#edf2f9",
        )
    app.setProperty("dark", dark)
    pal = app.palette()
    for role, value in [
        (QPalette.Window, bg),
        (QPalette.WindowText, fg),
        (QPalette.Text, fg),
        (QPalette.ButtonText, fg),
        (QPalette.Base, card),
        (QPalette.Button, card),
        (QPalette.Highlight, "#2265d8"),
        (QPalette.HighlightedText, "white"),
        (QPalette.PlaceholderText, muted),
        (QPalette.ToolTipBase, card),
        (QPalette.ToolTipText, fg),
    ]:
        pal.setColor(role, QColor(value))
    app.setPalette(pal)
    app.setStyleSheet(f"""
    QWidget {{font-family:'Microsoft YaHei UI';font-size:14px;color:{fg};}}
    QMainWindow,QDialog,QMessageBox,QStackedWidget,QScrollArea {{background:{bg};}}
    #sidebar {{background:{side};border-right:1px solid {line};}}
    #card {{background:{card};border:1px solid {line};border-radius:12px;}}
    #title {{font-size:25px;font-weight:700;}}
    #brand {{font-size:17px;font-weight:700;font-family:'Segoe UI';}}
    #heading {{font-size:16px;font-weight:600;}}
    #muted {{color:{muted};font-size:13px;}}
    #ruleError {{color:{"#ff9287" if dark else "#b72d20"};font-size:14px;}}
    QComboBox QLineEdit {{padding:0;border:0;background:transparent;}}
    #accent {{color:{accent};font-weight:600;}}
    #line {{background:{line};}}
    QLabel,QCheckBox {{background:transparent;}}
    QPushButton,QComboBox,QSpinBox,QLineEdit {{background:{card};border:1px solid {line};border-radius:6px;padding:6px 10px;min-height:20px;}}
    QLineEdit:focus,QSpinBox:focus,QComboBox:focus {{border:1px solid {accent};}}
    QPushButton:hover,QComboBox:hover {{background:{hover};}}
    QPushButton:pressed {{background:{tint};}}
    QPushButton#nav {{border:0;background:transparent;text-align:left;padding:11px 12px;}}
    QPushButton#nav:hover {{background:{hover};}}
    QPushButton#nav:checked {{background:{tint};color:{accent};font-weight:600;border-left:3px solid {accent};}}
    QPushButton#quiet {{background:transparent;border:0;padding:5px 7px;color:{accent};}}
    QPushButton#quiet:hover {{background:{tint};}}
    QPushButton#primary {{background:#2365dc;color:white;border-color:#2365dc;font-weight:600;padding:7px 15px;}}
    QPushButton#primary:hover {{background:#1956c7;}}
    QPushButton:disabled,QPushButton#quiet:disabled {{color:{muted};}}
    QPushButton#primary:disabled {{background:{line};color:{muted};border-color:{line};}}
    QTableView,QListWidget,QPlainTextEdit {{border:0;background:{card};selection-background-color:{tint};selection-color:{fg};outline:none;}}
    QTableView::item {{border-bottom:1px solid {line};padding-left:6px;}}
    QHeaderView::section {{border:none;background:{bg};padding:8px;color:{muted};font-weight:600;font-size:13px;text-align:left;}}
    QListWidget::item {{border-radius:6px;padding:8px;}}
    QListWidget::item:selected {{background:{tint};color:{accent};font-weight:600;}}
    QMenu,QComboBox QAbstractItemView {{background:{card};padding:5px;border:1px solid {line};selection-background-color:{tint};selection-color:{fg};}}
    QMenu::item {{padding:6px 18px;}}
    QMenu::item:selected {{background:{tint};}}
    QProgressBar {{border:none;background:{line};max-height:4px;}}
    QProgressBar::chunk {{background:#2365dc;}}
    QToolTip {{color:{fg};background:{card};border:1px solid {line};padding:5px;}}
    """)
