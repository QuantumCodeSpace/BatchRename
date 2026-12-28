import logging

from PySide6.QtCore import QObject, QRunnable, Signal


class Signals(QObject):
    result = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int)


class Job(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = Signals()

    def run(self):
        try:

            def throttled(n, total):
                if n == total or n % max(1, total // 200) == 0:
                    self.signals.progress.emit(n, total)

            result = self.fn(throttled)
        except Exception as e:
            logging.getLogger(__name__).exception("background operation")
            self.signals.failed.emit(str(e))
        else:
            self.signals.result.emit(result)
