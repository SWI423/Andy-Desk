"""桌面层主题 desktop/theme.py —— 浅绿卡片风（UI/UX 精修版）

颜色只在这里定义一次；语义 name 与旧版保持一致，方便后续抽浅/深两套。
本轮对齐 ui-design-showcase.html 的 Token 表：统计卡 31px、表格行高 38、
细滚动条、浅色 Tooltip、三色 Toast、中文权限弹窗。
"""

STYLE = """
* { font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; color: #244137; }
QMainWindow { background: #edf6f0; }
QWidget { background: transparent; }
QLabel { background: transparent; }
QWidget#root { background: #edf6f0; }
QToolTip {
    background: #ffffff; color: #244137; border: 1px solid #cfe2d6;
    border-radius: 6px; padding: 7px 9px; font-size: 12px;
}

/* ---------- 卡片与统计 ---------- */
QFrame#card {
    background: #ffffff;
    border: 1px solid #dfece4;
    border-radius: 16px;
}
QFrame#stat {
    background: #f7fbf8;
    border: 1px solid #e2efe7;
    border-radius: 11px;
}
QFrame#statFocus {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #f4fbf7, stop:1 #ebf7f0);
    border: 1.5px solid #2f7d62;
    border-radius: 11px;
}
QFrame#stat:hover, QFrame#statFocus:hover {
    border-color: #7fc4a6;
    background: #f2faf6;
}
QLabel#statValue { font-size: 31px; font-weight: 700; color: #7c9188; }
QFrame#statFocus QLabel#statValue { color: #2f7d62; }
QLabel#statUnit { color: #8a9c92; font-size: 11px; padding-bottom: 5px; }
QFrame#statFocus QLabel#statUnit { color: #2f7d62; }
QLabel#statCaption { color: #8a9c92; font-size: 11.5px; }
QLabel#statFocusTag {
    color: #2f7d62; background: rgba(255, 255, 255, 220);
    border: 1px solid #cfe9d9; border-radius: 5px;
    font-size: 9px; padding: 1px 5px;
}
QLabel#logo {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #3d9374, stop:1 #25604c);
    color: #ffffff; border-radius: 12px;
    font-size: 19px; font-weight: 700;
}
QLabel#appName { font-size: 18px; font-weight: 700; color: #173b2e; }
QLabel#h1 { font-size: 16px; font-weight: 600; color: #173b2e; }
QLabel#h2 { font-size: 13px; font-weight: 700; color: #276b53; }
QLabel#muted { color: #71877c; font-size: 12px; }
QLabel#datePill {
    color: #71877c; background: #ffffff; border: 1px solid #dfece4;
    border-radius: 11px; padding: 5px 12px; font-size: 11.5px;
}
QLabel#hintline {
    color: #244137; background: #f2faf5; border-radius: 8px;
    padding: 7px 10px; font-size: 11.5px;
}
QLabel#badge {
    background: #e6f5ec; color: #2f7d62; border: 1px solid #d5ebdf;
    border-radius: 10px; padding: 4px 10px; font-size: 12px;
}
QLabel#activity {
    background: #f2faf5; color: #3f6b57; border: 1px solid #dcefe4;
    border-radius: 8px; padding: 5px 10px; font-size: 12px;
}
QLabel#bubbleName { color: #2f7d62; font-weight: 700; font-size: 11px; }
QLabel#bubbleMeta { color: #8a9c92; font-size: 10.5px; }
QFrame#sampleBox {
    background: #f7fbf8; border: 1px dashed #d9eae0; border-radius: 12px;
}

QFrame#userBubble {
    background: #e7f5ed; border: 1px solid #d6eddf; border-radius: 14px;
}
QFrame#assistantBubble {
    background: #ffffff; border: 1px solid #dfeee5;
    border-left: 4px solid #62b394; border-radius: 14px;
}
QFrame#noticeBubble {
    background: #fff8e8; border: 1px solid #f0d9aa; border-radius: 12px;
}
QFrame#metaText {
    background: transparent; border: none; border-radius: 0;
}

/* ---------- 滚动区 ---------- */
QScrollArea#chatScroll { background: transparent; border: none; }
QWidget#chatBody { background: transparent; }
QScrollBar:vertical { background: transparent; width: 6px; margin: 0; }
QScrollBar::handle:vertical {
    background: #d3e5da; border-radius: 3px; min-height: 24px;
}
QScrollBar::handle:vertical:hover { background: #a9ccb8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 6px; margin: 0; }
QScrollBar::handle:horizontal {
    background: #d3e5da; border-radius: 3px; min-width: 24px;
}
QScrollBar::handle:horizontal:hover { background: #a9ccb8; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ---------- 页签 ---------- */
QTabWidget::pane {
    border: 1px solid #e2efe7; border-radius: 10px; background: #ffffff;
    top: -1px;
}
QTabBar::tab {
    background: transparent; padding: 8px 5px; margin-right: 0;
    border-bottom: 2px solid transparent; color: #71877c;
    border-radius: 6px 6px 0 0; font-size: 11px;
}
QTabBar::tab:hover { background: #f2faf5; color: #276b53; }
QTabBar::tab:selected {
    color: #2f7d62; border-bottom: 2px solid #2f7d62; font-weight: 700;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 transparent, stop:1 #e6f5ec);
}

/* ---------- 表格 ---------- */
QTableWidget {
    background: #ffffff; border: none; gridline-color: transparent;
    alternate-background-color: rgba(47, 125, 98, 8);
    selection-background-color: #e7f5ed; selection-color: #173b2e;
}
QTableWidget::item {
    padding: 4px 6px; border-bottom: 1px solid #eef5f0;
}
QHeaderView::section {
    background: #f7fbf8; border: none; border-bottom: 1px solid #e2efe7;
    padding: 8px 10px; color: #71877c; font-weight: 600; font-size: 11px;
}

/* ---------- 控件 ---------- */
QPushButton {
    background: #ffffff; border: 1px solid #d7e6dd; border-radius: 8px;
    padding: 6px 14px; color: #335246;
}
QPushButton:hover { background: #f1faf5; }
QPushButton:disabled { color: #9aada3; background: #f7fbf8; }
QPushButton#primary {
    background: #2f7d62; border: 1px solid #2f7d62; color: #ffffff;
    border-radius: 9px; padding: 7px 14px; font-weight: 600;
}
QPushButton#primary:hover { background: #276b53; }
QPushButton#danger { color: #b4534f; border-color: #f0d4d1; }
QPushButton#danger:hover { background: #fff5f4; }
QPushButton#ghost {
    border: none; color: #2f7d62; background: transparent; padding: 4px 7px;
}
QPushButton#ghost:hover { background: #edf8f2; }
QPushButton#pill {
    background: #f2faf5; border: 1px solid #e2efe7; border-radius: 14px;
    padding: 5px 12px; color: #276b53; font-size: 11px;
}
QPushButton#pill:hover { background: #e6f5ec; }
QPushButton#toolIcon {
    border: none; background: transparent; border-radius: 6px; padding: 0;
}
QPushButton#toolIcon:hover { background: #f2faf5; }
QPushButton#toolIcon:checked { background: #e6f5ec; }

QFrame#composer {
    background: #ffffff; border: 1px solid #d9eae0; border-radius: 11px;
}
QLineEdit#chatInput {
    border: none; background: transparent; padding: 6px 8px; color: #244137;
    font-size: 11.5px;
}
QLineEdit#chatInput:focus { border: none; }

QLineEdit, QTextEdit, QComboBox, QDateTimeEdit, QDateEdit, QTimeEdit {
    background: #ffffff; border: 1px solid #d7e6dd; border-radius: 8px;
    padding: 6px 10px;
}
QLineEdit:focus, QTextEdit:focus { border: 1px solid #2f7d62; }
QDateEdit::drop-down, QDateTimeEdit::drop-down {
    border: none; width: 24px;
}
QDateEdit::down-arrow, QDateTimeEdit::down-arrow {
    image: url(__CHEVRON__); width: 12px; height: 12px;
}
QCalendarWidget QWidget {
    background: #ffffff; color: #244137; alternate-background-color: #f7fbf8;
}
QCalendarWidget QToolButton {
    background: transparent; color: #276b53; border: none;
    padding: 4px 6px; font-weight: 600;
}
QCalendarWidget QToolButton:hover { background: #e9f6ee; border-radius: 5px; }
QCalendarWidget QMenu { background: #ffffff; color: #244137; }
QCalendarWidget QSpinBox {
    background: #ffffff; color: #244137; border: 1px solid #d7e6dd;
}
QCalendarWidget QAbstractItemView:enabled {
    background: #ffffff; color: #244137;
    selection-background-color: #2f7d62; selection-color: #ffffff;
}
QCalendarWidget QAbstractItemView:disabled { color: #b8c9c0; }
QMenu {
    background: #ffffff; border: 1px solid #d9eae0; border-radius: 8px;
    padding: 4px;
}
QMenu::item { padding: 6px 18px; border-radius: 5px; }
QMenu::item:selected { background: #e9f6ee; color: #276b53; }
QCheckBox { color: #4d675a; }
QDialog { background: #f7fbf8; }
QSplitter::handle { background: transparent; }

/* ---------- Toast（浅色三态） ---------- */
QLabel#toast {
    background: #eaf6ef; color: #276b53; border: 1px solid #cfe9d9;
    border-radius: 10px; padding: 10px 13px; font-size: 12px;
}
QLabel#toast[kind="ok"] {
    background: #eaf6ef; color: #276b53; border: 1px solid #cfe9d9;
}
QLabel#toast[kind="err"] {
    background: #fdeeed; color: #a34540; border: 1px solid #f0d4d1;
}
QLabel#toast[kind="info"] {
    background: #eaf3fa; color: #356d94; border: 1px solid #d2e2ed;
}

/* ---------- 权限确认框 ---------- */
QFrame#permHead { border-bottom: 1px solid #e3eee8; }
QLabel#permIcon {
    background: #fdf1e2; border: 1px solid #f2dfc2; border-radius: 11px;
}
QLabel#permTitle { font-size: 15px; font-weight: 700; color: #173b2e; }
QLabel#permSub { font-size: 11px; color: #71877c; }
QLabel#permBadge {
    font-size: 9.5px; padding: 3px 7px; border-radius: 5px;
    background: #fdf1e2; color: #bf7b2e; font-weight: 700;
}
QFrame#permRow { border-bottom: 1px solid #e8f0ea; }
QLabel#permKey { color: #71877c; font-size: 12px; }
QLabel#permVal { color: #244137; font-size: 12px; }
QLabel#permCode {
    color: #3c6d57; font-family: "Cascadia Code", Consolas, monospace;
    font-size: 11.5px; background: #f0f7f3; border-radius: 4px; padding: 2px 6px;
}
QLabel#permRiskWrite {
    color: #3a7ca5; background: #eaf3fa; border: 1px solid #d2e2ed;
    border-radius: 6px; padding: 2px 8px; font-size: 10.5px; font-weight: 700;
}
QLabel#permRiskExec {
    color: #b4534f; background: #fff5f4; border: 1px solid #f0d4d1;
    border-radius: 6px; padding: 2px 8px; font-size: 10.5px; font-weight: 700;
}
QLabel#permRiskNet {
    color: #7a6bb5; background: #f0edfa; border: 1px solid #e0d9f3;
    border-radius: 6px; padding: 2px 8px; font-size: 10.5px; font-weight: 700;
}
QLabel#permNote { color: #71877c; font-size: 10.5px; }
QPushButton#permDeny {
    min-width: 96px; border: 1px solid #d7e6dd; background: #ffffff;
    color: #335246; border-radius: 8px; padding: 7px 14px;
}
QPushButton#permDeny:hover { background: #f1faf5; }

/* ---------- 任务进度与状态 ---------- */
QProgressBar#taskBar {
    background: #e9f1eb; border: none; border-radius: 3px;
}
QProgressBar#taskBar::chunk {
    background: #3d9374; border-radius: 3px;
}
QLabel#statusTodo {
    color: #b45309; background: #fdf4e6; border-radius: 6px;
    font-size: 10px; font-weight: 700; padding: 2px 7px;
}
QLabel#statusDoing {
    color: #2f7d62; background: #e6f5ec; border-radius: 6px;
    font-size: 10px; font-weight: 700; padding: 2px 7px;
}
QLabel#statusDone {
    color: #5d6f65; background: #eef2ef; border-radius: 6px;
    font-size: 10px; font-weight: 700; padding: 2px 7px;
}

/* ---------- 能力页权限四色 ---------- */QLabel#permRead {
    color: #5d6f65; background: #eef2ef; border-radius: 6px;
    font-size: 10px; font-weight: 700; padding: 2px 7px;
}
QLabel#permWrite {
    color: #3a7ca5; background: #eaf3fa; border-radius: 6px;
    font-size: 10px; font-weight: 700; padding: 2px 7px;
}
QLabel#permExec {
    color: #bf7b2e; background: #fdf1e2; border-radius: 6px;
    font-size: 10px; font-weight: 700; padding: 2px 7px;
}
QLabel#permNet {
    color: #7a6bb5; background: #f0edfa; border-radius: 6px;
    font-size: 10px; font-weight: 700; padding: 2px 7px;
}
"""

import os
import sys


def _resource(name: str) -> str:
    """开发时取仓库 resources/，打包后取 PyInstaller 解包目录。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "resources", name).replace("\\", "/")


STYLE = STYLE.replace("__CHEVRON__", _resource("chevron_down.png"))
