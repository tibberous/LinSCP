from typing import Any, Callable
class _AnyQt:
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...
    def __call__(self, *args: Any, **kwargs: Any) -> Any: ...
    def __getattr__(self, name: str) -> Any: ...
    def __iter__(self): ...
    def connect(self, *args: Any, **kwargs: Any) -> Any: ...
    def emit(self, *args: Any, **kwargs: Any) -> Any: ...
    def start(self, *args: Any, **kwargs: Any) -> Any: ...
    def stop(self, *args: Any, **kwargs: Any) -> Any: ...
    @staticmethod
    def instance(*args: Any, **kwargs: Any) -> Any: ...
    @staticmethod
    def singleShot(*args: Any, **kwargs: Any) -> Any: ...

def Signal(*args: Any, **kwargs: Any) -> Any: ...
def Slot(*args: Any, **kwargs: Any) -> Callable[[Any], Any]: ...
def Property(*args: Any, **kwargs: Any) -> Any: ...
def __getattr__(name: str) -> Any: ...
Qt: Any
QObject: Any
QApplication: Any
QGuiApplication: Any
QWidget: Any
QDialog: Any
QDialogButtonBox: Any
QLineEdit: Any
QComboBox: Any
QFrame: Any
QLabel: Any
QVBoxLayout: Any
QHBoxLayout: Any
QGridLayout: Any
QFormLayout: Any
QPushButton: Any
QTextEdit: Any
QTextBrowser: Any
QPlainTextEdit: Any
QMainWindow: Any
QMenu: Any
QMenuBar: Any
QAction: Any
QActionGroup: Any
QFileDialog: Any
QMessageBox: Any
QCheckBox: Any
QRadioButton: Any
QListWidget: Any
QListWidgetItem: Any
QTreeWidget: Any
QTreeWidgetItem: Any
QSplitter: Any
QScrollArea: Any
QScrollBar: Any
QToolButton: Any
QTabBar: Any
QTableWidget: Any
QSpinBox: Any
QSlider: Any
QProgressBar: Any
QGroupBox: Any
QInputDialog: Any
QShortcut: Any
QPrinter: Any
QPrintDialog: Any
QPrinterInfo: Any
QPrintPreviewWidget: Any
QUrl: Any
QPixmap: Any
QColor: Any
QPainter: Any
QLinearGradient: Any
QBrush: Any
QFont: Any
QPen: Any
QRect: Any
QPoint: Any
QPointF: Any
QSize: Any
QSizePolicy: Any
QEvent: Any
QByteArray: Any
QBuffer: Any
QIODevice: Any
QPalette: Any
QTextDocument: Any
QTextCursor: Any
QDesktopServices: Any
QKeySequence: Any
QWebEngineView: Any
QWebEnginePage: Any
QWebEngineProfile: Any
QWebChannel: Any
QPdfDocument: Any
QPdfView: Any
QMovie: Any
QMediaPlayer: Any
QAudioOutput: Any
QMediaDevices: Any
QSoundEffect: Any
QSvgRenderer: Any
QButtonGroup: Any
QAbstractButton: Any
QAbstractItemView: Any
QGraphicsDropShadowEffect: Any
QTimer: Any
QThread: Any
