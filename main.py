import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLockFile, QTranslator
from PySide6.QtWidgets import QApplication, QMessageBox

from batchrename import VERSION
from batchrename.window import Window


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("BatchRename")
    app.setApplicationVersion(VERSION)
    translator = QTranslator(app)
    if translator.load(
        "qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.TranslationsPath)
    ):
        app.installTranslator(translator)
    frozen = getattr(sys, "frozen", False)
    root = Path(sys.executable if frozen else __file__).resolve().parent
    data = root / "data"
    try:
        data.mkdir(exist_ok=True)
        lock = QLockFile(str(data / "run.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise RuntimeError("此目录已有实例运行，或 data 目录不可写。")
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(message)s",
            handlers=[
                RotatingFileHandler(
                    data / "app.log",
                    maxBytes=1024 * 1024,
                    backupCount=2,
                    encoding="utf8",
                )
            ],
        )
        window = Window(
            data, [Path(sys.executable), Path(sys._MEIPASS)] if frozen else []
        )
    except Exception as e:
        logging.getLogger(__name__).exception("startup failed")
        QMessageBox.critical(None, "BatchRename", f"启动失败。\n{e}")
        return 1
    window.show()
    inputs = [arg for arg in sys.argv[1:] if Path(arg).is_absolute()]
    if inputs:
        window.import_paths(inputs)
    result = app.exec()
    lock.unlock()
    return result


if __name__ == "__main__":
    sys.exit(main())
