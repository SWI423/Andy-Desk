"""
桌面层 main_window.py
- 左：三线看板（学习/工作/生活）+ 提醒 / 记忆 / 知识 / 能力页
- 右：对话 + 工具调用
- 状态栏：今日概览
扩展性：任务/提醒页只依赖 core 层的公开函数；新增能力只需在 core/tools.py 注册工具
"""

import json
import os
import threading
from datetime import datetime, timedelta

from PyQt6.QtCore import (Qt, QThread, pyqtSignal, QObject, QTimer, QSettings,
                          QSize, QDate, QTime)
from PyQt6.QtGui import QColor, QAction
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTabWidget,
    QTableWidget, QTableWidgetItem, QPushButton, QLineEdit,
    QLabel, QDialog, QFormLayout, QComboBox, QDateTimeEdit, QDateEdit, QTimeEdit,
    QCheckBox, QTextEdit, QMessageBox, QAbstractItemView, QHeaderView,
    QStackedWidget, QApplication, QDialogButtonBox, QFrame, QScrollArea,
    QSizePolicy, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QDoubleSpinBox, QFileDialog,
    QProgressBar, QMenu,
    QTextBrowser,
)

from config import (APP_NAME, CAPABILITIES_DIR, DOMAINS, USER_DATA_DIR,
                    ensure_dirs, paths_report)
from core import (db, tasks, scheduler, voice, asr, memory, rag, audit,
                  capabilities, llm, permissions, routine, reminder_sound)
from core.agent_runtime import AgentRuntime
from desktop.ui_widgets import (
    ActivityLine, ClickableFrame, ElideLabel, EmptyState, IconButton, PermissionDialog,
    apply_table_style, apply_tooltips, icon_pixmap, make_icon, now_hm, perm_chip,
    render_markdown_html,
)


def notify(widget: QWidget, text: str, kind: str = "ok", ms: int = 2000):
    """页面里的小反馈统一走主窗口底部 Toast，不弹打断式对话框。"""
    win = widget.window()
    if hasattr(win, "_toast"):
        win._toast(text, kind, ms)


def desc_cell(text: str, version: str = "") -> QWidget:
    """能力页说明列：第一行说明，第二行小字版本。"""
    box = QWidget()
    box.setStyleSheet("background:transparent;")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(4, 0, 4, 0)
    lay.setSpacing(0)
    main = ElideLabel(str(text), "#233b31", 8.6)
    lay.addWidget(main)
    sub = QLabel(f"v{version}" if version else "")
    sub.setStyleSheet("color:#7c9188; background:transparent; font-size:9.5px;")
    sub.setFixedHeight(14)
    sub.setVisible(bool(version))
    lay.addWidget(sub)
    return box


def chip_cell(text: str) -> QWidget:
    """权限标签按内容宽度靠左，不把整格染成色块。"""
    box = QWidget()
    box.setStyleSheet("background:transparent;")
    lay = QHBoxLayout(box)
    lay.setContentsMargins(4, 0, 4, 0)
    lay.setSpacing(0)
    lay.addWidget(perm_chip(text), 0, Qt.AlignmentFlag.AlignVCenter)
    lay.addStretch(1)
    return box


def progress_cell(value: int) -> QWidget:
    """进度列：3px 细条 + 百分比，比纯文字更快扫读。"""
    box = QWidget()
    box.setStyleSheet("background:transparent;")
    lay = QHBoxLayout(box)
    lay.setContentsMargins(4, 0, 4, 0)
    lay.setSpacing(6)
    bar = QProgressBar()
    bar.setObjectName("taskBar")
    bar.setRange(0, 100)
    bar.setValue(max(0, min(100, int(value or 0))))
    bar.setTextVisible(False)
    bar.setFixedHeight(6)
    bar.setFixedWidth(46)
    lay.addWidget(bar, 0, Qt.AlignmentFlag.AlignVCenter)
    pct = QLabel(f"{int(value or 0)}%")
    pct.setStyleSheet("color:#4d675a; font-size:11px; background:transparent;")
    lay.addWidget(pct)
    lay.addStretch(1)
    return box


def status_chip(text: str, status: str) -> QWidget:
    box = QWidget()
    box.setStyleSheet("background:transparent;")
    lay = QHBoxLayout(box)
    lay.setContentsMargins(4, 0, 4, 0)
    lay.setSpacing(0)
    label = QLabel(text)
    label.setObjectName({"doing": "statusDoing", "done": "statusDone"}.get(
        status, "statusTodo"))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setFixedHeight(20)
    lay.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
    lay.addStretch(1)
    return box


# ============ 后台线程 ============

class ChatWorker(QThread):
    """一次对话在子线程里跑，Agent 事件通过信号回主线程"""
    event = pyqtSignal(dict)

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.text = text
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        try:
            AgentRuntime(on_event=self.event.emit).run(
                self.text, should_stop=self._stop.is_set)
        except Exception as e:
            self.event.emit({"type": "error", "kind": type(e).__name__,
                             "message": str(e)})
            self.event.emit({"type": "done", "reply": "", "tools_called": [],
                             "tool_results": [], "error": str(e),
                             "cancelled": False})


class ASRWorker(QThread):
    """麦克风录音 + Vosk 识别放到子线程，避免卡住窗口。"""
    partial = pyqtSignal(str)
    done = pyqtSignal(str)
    error = pyqtSignal(str)
    state = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        try:
            self.state.emit("loading")
            asr.load_model()  # 先加载模型，界面能显示“准备中”
            self.state.emit("listening")
            text = asr.record_until(
                self._stop,
                on_partial=lambda s: self.partial.emit(s),
            )
            self.done.emit(text)
        except asr.AsrError as e:
            self.error.emit(str(e))
        except Exception as e:
            self.error.emit(f"语音识别失败：{e}")


class SchedulerBridge(QObject):
    fired = pyqtSignal(dict)


class MCPConfirmBridge(QObject):
    """后台对话线程 -> 主线程弹确认框：跨线程不能直接开 QMessageBox"""
    ask = pyqtSignal(str, str, dict, object, object)


class ApprovalBridge(QObject):
    """权限闸门：后台线程问，主线程弹"""
    ask = pyqtSignal(str, str, dict, object, object)


class RoutineBridge(QObject):
    """例程后台线程 -> 主线程预览"""
    preview = pyqtSignal(dict)


# ============ 任务编辑对话框 ============

class TaskDialog(QDialog):
    def __init__(self, task: dict = None, default_domain: str = "life", parent=None):
        super().__init__(parent)
        self.task = task
        self.setWindowTitle("编辑任务" if task else "新建任务")
        self.setMinimumWidth(540)

        form = QFormLayout(self)
        self.title_edit = QLineEdit(task["title"] if task else "")
        form.addRow("任务", self.title_edit)

        self.domain_box = QComboBox()
        for k, v in DOMAINS.items():
            self.domain_box.addItem(v, k)
        idx = list(DOMAINS).index(default_domain) if default_domain in DOMAINS else 2
        self.domain_box.setCurrentIndex(idx if not task else list(DOMAINS).index(task["domain"]))
        form.addRow("领域", self.domain_box)

        self.priority_box = QComboBox()
        for p, text in ((1, "高"), (2, "中"), (3, "低")):
            self.priority_box.addItem(text, p)
        if task:
            self.priority_box.setCurrentIndex({1: 0, 2: 1, 3: 2}.get(task["priority"], 1))
        form.addRow("优先级", self.priority_box)

        self.due_check = QCheckBox("设置截止时间")
        self.due_date = QDateEdit()
        self.due_date.setCalendarPopup(True)
        self.due_date.setDisplayFormat("yyyy-MM-dd")
        self.due_date.setMinimumWidth(142)
        self.due_time = QTimeEdit()
        self.due_time.setDisplayFormat("HH:mm")
        self.due_time.setWrapping(True)
        self.due_time.setMinimumWidth(84)
        default_due = (datetime.now() + timedelta(days=1)).replace(
            hour=20, minute=0, second=0, microsecond=0)
        if task and task["due_at"]:
            try:
                dt = datetime.strptime(task["due_at"], "%Y-%m-%d %H:%M")
            except ValueError:
                dt = datetime.strptime(task["due_at"], "%Y-%m-%d")
            self.due_check.setChecked(True)
        else:
            dt = default_due
        self.due_date.setDate(QDate(dt.year, dt.month, dt.day))
        self.due_time.setTime(QTime(dt.hour, dt.minute))

        due_box = QWidget()
        due_lay = QHBoxLayout(due_box)
        due_lay.setContentsMargins(0, 0, 0, 0)
        due_lay.setSpacing(6)
        due_lay.addWidget(self.due_date)
        due_lay.addWidget(self.due_time)
        quick = QHBoxLayout()
        quick.setSpacing(4)
        for label, days, hour in (("今天 18:00", 0, 18),
                                  ("明天 20:00", 1, 20),
                                  ("明早 08:00", 1, 8)):
            b = QPushButton(label)
            b.setObjectName("pill")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(
                lambda _=False, d=days, h=hour: self._quick_due(d, h))
            quick.addWidget(b)
        due_lay.addLayout(quick)
        due_lay.addStretch(1)

        due_row = QHBoxLayout()
        due_row.addWidget(self.due_check)
        due_row.addWidget(due_box, 1)
        form.addRow("截止", due_row)
        enabled = bool(task and task["due_at"])
        self.due_check.setChecked(enabled)
        self._set_due_enabled(enabled)
        self.due_check.toggled.connect(self._set_due_enabled)
        # 直接改日期或时间就视为要设截止，不用先去勾复选框
        self.due_date.dateChanged.connect(lambda _: self.due_check.setChecked(True))
        self.due_time.timeChanged.connect(lambda _: self.due_check.setChecked(True))

        self.notes_edit = QTextEdit(task["notes"] or "" if task else "")
        self.notes_edit.setFixedHeight(70)
        form.addRow("备注", self.notes_edit)

        btns = QHBoxLayout()
        btns.addStretch(1)
        ok = QPushButton("保存")
        ok.setObjectName("primary")
        cancel = QPushButton("取消")
        ok.clicked.connect(self._on_ok)
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        form.addRow(btns)

    def _quick_due(self, days: int, hour: int):
        target = datetime.now() + timedelta(days=days)
        self.due_check.setChecked(True)
        self.due_date.setDate(QDate(target.year, target.month, target.day))
        self.due_time.setTime(QTime(hour, 0))

    def _set_due_enabled(self, enabled: bool):
        # 两个控件始终可编辑；勾选框只决定保存时带不带截止时间
        self.due_date.setEnabled(True)
        self.due_time.setEnabled(True)

    def _on_ok(self):
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, "提示", "任务标题不能为空")
            return
        self.accept()

    def values(self) -> dict:
        due = None
        if self.due_check.isChecked():
            due = (f"{self.due_date.date().toString('yyyy-MM-dd')} "
                   f"{self.due_time.time().toString('HH:mm')}")
        return {
            "title": self.title_edit.text().strip(),
            "domain": self.domain_box.currentData(),
            "priority": self.priority_box.currentData(),
            "due_at": due,
            "notes": self.notes_edit.toPlainText().strip(),
        }


# ============ 提醒编辑对话框 ============

class ReminderDialog(QDialog):
    def __init__(self, reminder: dict = None, parent=None):
        super().__init__(parent)
        self.reminder = reminder
        self.setWindowTitle("编辑提醒" if reminder else "新建提醒")
        self.setMinimumWidth(500)
        form = QFormLayout(self)

        self.content_edit = QLineEdit(reminder["content"] if reminder else "")
        self.content_edit.setPlaceholderText("要提醒什么")
        form.addRow("内容", self.content_edit)

        self.type_box = QComboBox()
        self.type_box.addItem("一次性", "once")
        self.type_box.addItem("每天", "daily")
        self.type_box.addItem("每周", "weekly")
        form.addRow("重复", self.type_box)

        self.stack = QStackedWidget()

        once = QWidget()
        once_lay = QHBoxLayout(once)
        once_lay.setContentsMargins(0, 0, 0, 0)
        once_lay.setSpacing(6)
        self.once_date = QDateEdit()
        self.once_date.setCalendarPopup(True)
        self.once_date.setDisplayFormat("yyyy-MM-dd")
        self.once_date.setMinimumWidth(124)
        self.once_time = QTimeEdit()
        self.once_time.setDisplayFormat("HH:mm")
        self.once_time.setWrapping(True)
        self.once_time.setMinimumWidth(78)
        now = datetime.now().replace(second=0, microsecond=0)
        self.once_date.setDate(QDate(now.year, now.month, now.day))
        self.once_time.setTime(QTime(now.hour, now.minute))
        once_lay.addWidget(self.once_date)
        once_lay.addWidget(self.once_time)
        once_lay.addStretch(1)
        self.stack.addWidget(once)

        self.daily_edit = QTimeEdit()
        self.daily_edit.setDisplayFormat("HH:mm")
        self.daily_edit.setWrapping(True)
        self.stack.addWidget(self.daily_edit)

        weekly = QWidget()
        wl = QHBoxLayout(weekly)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(6)
        self.week_box = QComboBox()
        for i, t in enumerate(["周一", "周二", "周三", "周四", "周五", "周六", "周日"], start=1):
            self.week_box.addItem(t, i)
        self.week_time = QTimeEdit()
        self.week_time.setDisplayFormat("HH:mm")
        self.week_time.setWrapping(True)
        wl.addWidget(self.week_box)
        wl.addWidget(self.week_time, 1)
        wl.addStretch(1)
        self.stack.addWidget(weekly)

        form.addRow("时间", self.stack)
        self.type_box.currentIndexChanged.connect(self.stack.setCurrentIndex)

        if reminder:
            idx = self.type_box.findData(reminder.get("rule_type"))
            self.type_box.setCurrentIndex(max(0, idx))
            self.stack.setCurrentIndex(max(0, idx))
            expr = (reminder.get("rule_expr") or "").strip()
            if reminder.get("rule_type") == "once":
                try:
                    dt = datetime.strptime(expr, "%Y-%m-%d %H:%M")
                    self.once_date.setDate(QDate(dt.year, dt.month, dt.day))
                    self.once_time.setTime(QTime(dt.hour, dt.minute))
                except ValueError:
                    pass
            elif reminder.get("rule_type") == "daily":
                t = QTime.fromString(expr, "HH:mm")
                if t.isValid():
                    self.daily_edit.setTime(t)
            elif reminder.get("rule_type") == "weekly":
                parts = expr.split()
                if parts:
                    n = scheduler.parse_week(parts[0])
                    wi = self.week_box.findData(n)
                    if wi >= 0:
                        self.week_box.setCurrentIndex(wi)
                if len(parts) > 1:
                    t = QTime.fromString(parts[1], "HH:mm")
                    if t.isValid():
                        self.week_time.setTime(t)

        note = QLabel("提示音在「提醒」页的「铃声」里选择，支持导入本地 wav / mp3 / ogg。")
        note.setObjectName("muted")
        note.setWordWrap(True)
        form.addRow(note)

        btns = QHBoxLayout()
        btns.addStretch(1)
        ok = QPushButton("保存")
        ok.setObjectName("primary")
        cancel = QPushButton("取消")
        ok.clicked.connect(self._on_ok)
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        form.addRow(btns)

    def _on_ok(self):
        if not self.content_edit.text().strip():
            QMessageBox.warning(self, "提示", "提醒内容不能为空")
            return
        self.accept()

    def values(self) -> dict:
        rt = self.type_box.currentData()
        if rt == "once":
            expr = (f"{self.once_date.date().toString('yyyy-MM-dd')} "
                    f"{self.once_time.time().toString('HH:mm')}")
        elif rt == "daily":
            expr = self.daily_edit.time().toString("HH:mm")
        else:
            expr = f"{self.week_box.currentData()} {self.week_time.time().toString('HH:mm')}"
        return {"content": self.content_edit.text().strip(), "rule_type": rt, "rule_expr": expr}


class TaskOverviewDialog(QDialog):
    """统计卡点开的轻量清单：双击一条跳到对应页并选中。"""

    def __init__(self, title: str, rows: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(700, 380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(10)

        head = QLabel(title)
        head.setObjectName("h2")
        lay.addWidget(head)

        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["任务", "领域", "截止", "状态"])
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(1, 64)
        table.setColumnWidth(2, 152)
        table.setColumnWidth(3, 80)
        table.setRowCount(len(rows))
        for i, t in enumerate(rows):
            item = QTableWidgetItem(t["title"])
            item.setData(Qt.ItemDataRole.UserRole, t["id"])
            table.setItem(i, 0, item)
            table.setItem(i, 1, QTableWidgetItem(DOMAINS.get(t["domain"], t["domain"])))
            table.setItem(i, 2, QTableWidgetItem(t.get("due_at") or "—"))
            table.setCellWidget(i, 3, status_chip(t.get("status_text", ""), t.get("status", "")))
        apply_table_style(table)
        lay.addWidget(table, 1)
        self.table = table

        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("关闭")
        close.clicked.connect(self.reject)
        open_btn = QPushButton("打开")
        open_btn.setObjectName("primary")
        open_btn.clicked.connect(self.accept)
        row.addWidget(close)
        row.addWidget(open_btn)
        lay.addLayout(row)

        table.doubleClicked.connect(lambda _: self.accept())
        if rows:
            table.setCurrentCell(0, 0)

    def selected_id(self):
        r = self.table.currentRow()
        if r < 0:
            return None
        item = self.table.item(r, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None


# ============ 单领域任务页 ============

class TaskPage(QWidget):
    changed = pyqtSignal()

    def __init__(self, domain: str, parent=None):
        super().__init__(parent)
        self.domain = domain
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)

        self.count_label = QLabel("0 项")
        self.count_label.setObjectName("muted")
        lay.addWidget(self.count_label)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["任务", "截止", "进度", "状态"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 96)
        self.table.setColumnWidth(2, 88)
        self.table.setColumnWidth(3, 72)
        self.table.doubleClicked.connect(lambda _: self.edit_task())
        apply_table_style(self.table)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.empty = EmptyState(
            "还没有任务。点下面新建第一件，或直接在右侧对 Andy 说。",
            "新建任务", self.new_task, icon="book")
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack, 1)

        row = QHBoxLayout()
        for text, slot, name in (
            ("新建", self.new_task, "primary"),
            ("开始", lambda: self.set_status("doing"), ""),
            ("完成", lambda: self.set_status("done"), ""),
            ("编辑", self.edit_task, ""),
            ("删除", self.delete_task, "danger"),
        ):
            b = QPushButton(text)
            if name:
                b.setObjectName(name)
            b.clicked.connect(slot)
            row.addWidget(b)
        lay.addLayout(row)

        self.refresh()

    # ---- 数据 ----
    def refresh(self):
        show_done = getattr(self, "_show_done", False)
        rows = tasks.list_tasks(domain=self.domain, include_done=show_done)
        # 先清空再建行：否则 setCellWidget 留下的旧控件会叠在新行上
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        today = datetime.now().strftime("%Y-%m-%d")
        for i, t in enumerate(rows):
            title_item = QTableWidgetItem(t["title"])
            title_item.setData(Qt.ItemDataRole.UserRole, t["id"])
            if t["priority"] == 1:
                title_item.setForeground(QColor("#b91c1c"))
            if t["due_at"] and t["due_at"][:10] < today and t["status"] != "done":
                title_item.setForeground(QColor("#b45309"))
            self.table.setItem(i, 0, title_item)
            due_full = t["due_at"] or "—"
            due_short = due_full[5:16] if len(due_full) > 10 else due_full
            due_item = QTableWidgetItem(due_short)
            due_item.setToolTip(due_full)
            self.table.setItem(i, 1, due_item)
            self.table.setCellWidget(i, 2, progress_cell(t["progress"]))
            self.table.setCellWidget(i, 3, status_chip(t["status_text"], t["status"]))
        total = len(tasks.list_tasks(domain=self.domain, include_done=True))
        done = len([t for t in tasks.list_tasks(domain=self.domain, include_done=True)
                    if t["status"] == "done"])
        open_n = len(tasks.list_tasks(domain=self.domain, include_done=False))
        self.count_label.setText(f"未完成 {open_n} 项 · 累计 {total} 项（完成 {done}）")
        self.stack.setCurrentWidget(self.empty if not rows else self.table)
        apply_tooltips(self.table)

    def current_id(self):
        r = self.table.currentRow()
        if r < 0:
            return None
        item = self.table.item(r, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def select_task(self, task_id: int) -> bool:
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == task_id:
                self.table.setCurrentCell(r, 0)
                self.table.scrollToItem(item)
                self.table.setFocus()
                return True
        return False

    # ---- 动作 ----
    def new_task(self):
        dlg = TaskDialog(default_domain=self.domain, parent=self)
        if dlg.exec():
            v = dlg.values()
            r = tasks.create_task(**v, source="manual")
            self.refresh()
            self.changed.emit()
            if r.get("duplicate"):
                notify(self, f"已有同名任务 · 未重复创建「{v['title']}」", "info")
            else:
                notify(self, f"已保存 · 任务「{v['title']}」", "ok")

    def edit_task(self):
        tid = self.current_id()
        if not tid:
            return
        task = tasks.get_task(tid)
        if not task:
            return
        dlg = TaskDialog(task=task, parent=self)
        if dlg.exec():
            v = dlg.values()
            tasks.update_task(tid, title=v["title"], priority=v["priority"],
                              due_at=v["due_at"], notes=v["notes"], domain=v["domain"])
            self.refresh()
            self.changed.emit()
            notify(self, f"已保存 · 任务「{v['title']}」", "ok")

    def set_status(self, status: str):
        tid = self.current_id()
        if not tid:
            QMessageBox.information(self, "提示", "先选中一条任务")
            return
        tasks.update_task(tid, status=status)
        self.refresh()
        self.changed.emit()
        notify(self, {"doing": "已标记为进行中",
                      "done": "已标记为已完成"}.get(status, "状态已更新"), "ok")

    def delete_task(self):
        tid = self.current_id()
        if not tid:
            return
        t = tasks.get_task(tid)
        if QMessageBox.question(self, "删除任务", f"确定删除「{t['title']}」？") == QMessageBox.StandardButton.Yes:
            tasks.delete_task(tid)
            self.refresh()
            self.changed.emit()
            notify(self, f"已删除 · 任务「{t['title']}」", "info")

    def toggle_done(self, show: bool):
        self._show_done = show
        self.refresh()


# ============ 提醒页 ============

class ReminderPage(QWidget):
    changed = pyqtSignal()

    def __init__(self, sched: scheduler.Scheduler, parent=None):
        super().__init__(parent)
        self.sched = sched
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)

        self.hint = QLabel("提醒由后台心跳每 30 秒检查一次；程序关着的时候不会响。双击一条提醒可以改内容或时间。")
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

        self.settings = QSettings("AndyDesk", "Andy")

        self.list = QTableWidget(0, 3)
        self.list.setHorizontalHeaderLabels(["内容", "规则", "下次"])
        self.list.verticalHeader().setVisible(False)
        self.list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.list.setColumnWidth(1, 160)
        self.list.setColumnWidth(2, 130)
        self.list.doubleClicked.connect(lambda _: self.edit_reminder())
        apply_table_style(self.list)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.list)
        self.empty = EmptyState(
            "还没有提醒。点下面新建一条，或对 Andy 说「每天 22:30 提醒我打卡」。",
            "新建提醒", self.new_reminder, icon="bell")
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack, 1)

        row = QHBoxLayout()
        for text, slot, name in (
            ("新建", self.new_reminder, "primary"),
            ("编辑", self.edit_reminder, ""),
            ("启用/停用", self.toggle, ""),
            ("测试", self.test_fire, ""),
            ("铃声", self._ring_menu, ""),
            ("删除", self.delete, "danger"),
        ):
            b = QPushButton(text)
            if name:
                b.setObjectName(name)
            b.clicked.connect(slot)
            row.addWidget(b)
            if text == "铃声":
                self.ring_btn = b
        lay.addLayout(row)
        self._update_ring_tip()
        self.refresh()

    def refresh(self):
        rows = scheduler.list_reminders(enabled_only=False)
        self.list.setRowCount(len(rows))
        for i, r in enumerate(rows):
            item = QTableWidgetItem(r["content"])
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            if not r["enabled"]:
                item.setForeground(QColor("#94a3b8"))
            self.list.setItem(i, 0, item)
            rule = r["rule_desc"] + ("" if r["enabled"] else "（停用）")
            self.list.setItem(i, 1, QTableWidgetItem(rule))
            self.list.setItem(i, 2, QTableWidgetItem((r["next_fire_at"] or "—")[:16]))
        self.stack.setCurrentWidget(self.empty if not rows else self.list)
        apply_tooltips(self.list)

    def current_id(self):
        r = self.list.currentRow()
        if r < 0:
            return None
        item = self.list.item(r, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def select_reminder(self, reminder_id: int) -> bool:
        for r in range(self.list.rowCount()):
            item = self.list.item(r, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == reminder_id:
                self.list.setCurrentCell(r, 0)
                self.list.scrollToItem(item)
                self.list.setFocus()
                return True
        return False

    def new_reminder(self):
        dlg = ReminderDialog(parent=self)
        if dlg.exec():
            r = scheduler.create_reminder(**dlg.values())
            if not r.get("ok"):
                notify(self, f"提醒没有建成 · {r.get('error', '未知错误')}", "err")
            else:
                notify(self, "已保存 · 提醒已加入列表", "ok")
            self.refresh()
            self.changed.emit()

    def edit_reminder(self):
        rid = self.current_id()
        if not rid:
            return
        row = db.query_one("SELECT * FROM reminders WHERE id=?", (rid,))
        if not row:
            return
        dlg = ReminderDialog(reminder=row, parent=self)
        if dlg.exec():
            v = dlg.values()
            res = scheduler.update_reminder(rid, **v)
            if not res.get("ok"):
                notify(self, f"没有保存 · {res.get('error', '未知错误')}", "err")
            else:
                notify(self, f"已保存 · 下次 {res.get('next_fire_at', '')}", "ok")
            self.refresh()
            self.changed.emit()

    def _ring_setting(self) -> str:
        return str(self.settings.value("reminder_sound", "", type=str) or "")

    def _update_ring_tip(self):
        if hasattr(self, "ring_btn"):
            self.ring_btn.setToolTip(f"当前提示音：{reminder_sound.label(self._ring_setting())}")

    def _ring_menu(self, *_):
        menu = QMenu(self)
        choose = QAction("选择本地铃声…", self)
        choose.triggered.connect(self._choose_ring)
        menu.addAction(choose)
        play = QAction("试听当前铃声", self)
        play.triggered.connect(lambda: reminder_sound.play(self._ring_setting()))
        menu.addAction(play)
        default = QAction("恢复默认铃声", self)
        default.triggered.connect(self._default_ring)
        menu.addAction(default)
        off = QAction("关闭提示音", self)
        off.triggered.connect(self._off_ring)
        menu.addAction(off)
        menu.exec(self.ring_btn.mapToGlobal(self.ring_btn.rect().bottomLeft()))

    def _choose_ring(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择提醒铃声", "",
            "音频文件 (*.wav *.mp3 *.ogg)")
        if not path:
            return
        try:
            dst = reminder_sound.import_file(path)
        except Exception as e:
            notify(self, f"导入失败 · {e}", "err")
            return
        self.settings.setValue("reminder_sound", dst)
        self._update_ring_tip()
        reminder_sound.play(dst)
        notify(self, f"铃声已换成「{os.path.basename(dst)}」", "ok")

    def _default_ring(self):
        self.settings.setValue("reminder_sound", "")
        self._update_ring_tip()
        reminder_sound.play("")
        notify(self, "已恢复默认铃声", "ok")

    def _off_ring(self):
        self.settings.setValue("reminder_sound", "off")
        self._update_ring_tip()
        notify(self, "已关闭提醒提示音", "info")

    def toggle(self):
        rid = self.current_id()
        if not rid:
            QMessageBox.information(self, "提示", "先选中一条提醒")
            return
        r = db.query_one("SELECT enabled FROM reminders WHERE id=?", (rid,))
        if not r:
            return
        res = scheduler.set_enabled(rid, not bool(r["enabled"]))
        if not res.get("ok"):
            notify(self, f"操作失败 · {res.get('error', '')}", "err")
        else:
            notify(self, "已停用 · 不再触发" if r["enabled"] else "已启用 · 会继续提醒",
                   "info")
        self.refresh()
        self.changed.emit()

    def test_fire(self):
        rid = self.current_id()
        if rid:
            self.sched.fire_now(rid)

    def delete(self):
        rid = self.current_id()
        if not rid:
            return
        if QMessageBox.question(self, "删除提醒", "确定删除这条提醒？") == QMessageBox.StandardButton.Yes:
            scheduler.delete_reminder(rid)
            self.refresh()
            self.changed.emit()
            notify(self, "已删除 · 提醒", "info")


# ============ 音色选择 ============

class VoiceDialog(QDialog):
    """回复语种和朗读音色分开选；音色默认跟随语种"""

    def __init__(self, current_language: str = "auto",
                 current_voice: str = "follow", parent=None):
        super().__init__(parent)
        self.setWindowTitle("选择 Andy 的语种与音色")
        self.setMinimumWidth(600)
        form = QFormLayout(self)

        self.language_combo = QComboBox()
        for key, label in voice.language_choices():
            self.language_combo.addItem(label, key)
        idx = max(0, self.language_combo.findData(current_language))
        self.language_combo.setCurrentIndex(idx if idx >= 0 else 0)

        self.voice_combo = QComboBox()
        for key, label in voice.voice_choices():
            self.voice_combo.addItem(label, key)
        idx = max(0, self.voice_combo.findData(current_voice))
        self.voice_combo.setCurrentIndex(idx if idx >= 0 else 0)

        form.addRow("回复语种", self.language_combo)
        form.addRow("朗读音色", self.voice_combo)

        self.warning = QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("color:#b45309;")
        form.addRow(self.warning)

        note = QLabel("音色默认「跟随语种」，会按回复语种自动选对应音色。"
                      "也可以单独指定音色；跨语言朗读可能不自然，"
                      "界面会提示，但不会阻止你继续。")
        note.setWordWrap(True)
        form.addRow(note)

        self.language_combo.currentIndexChanged.connect(self._update_warning)
        self.voice_combo.currentIndexChanged.connect(self._update_warning)
        self._update_warning()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _update_warning(self):
        text = voice.mismatch_warning(self.language_mode(), self.voice_mode())
        self.warning.setText(text or "当前组合的语种与音色匹配。")

    def language_mode(self) -> str:
        return self.language_combo.currentData() or "auto"

    def voice_mode(self) -> str:
        return self.voice_combo.currentData() or "follow"


# ============ 对话气泡 ============

class MessageBubble(QFrame):
    """一条左右分列的气泡；Andy 在左，用户和通知靠右/居中。"""

    clicked = pyqtSignal(int)

    def __init__(self, role: str, text: str = "", parent=None, reminder_id: int = 0):
        super().__init__(parent)
        self.role = role
        self.reminder_id = int(reminder_id or 0)
        self.raw_text = text or ""
        self._thinking = role == "assistant" and not text
        self.setObjectName({
            "user": "userBubble",
            "assistant": "assistantBubble",
            "notice": "noticeBubble",
            "meta": "metaText",
        }.get(role, "assistantBubble"))
        self.setSizePolicy(QSizePolicy.Policy.Preferred,
                           QSizePolicy.Policy.Minimum)
        if self.reminder_id:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("点击编辑这条提醒")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(*(2, 2, 2, 2) if role == "meta" else (14, 10, 14, 10))
        lay.setSpacing(3)

        if role == "assistant":
            name = QLabel(APP_NAME)
            name.setObjectName("bubbleName")
            lay.addWidget(name)

        self.body = QLabel(text or ("正在思考…" if self._thinking else ""))
        self.body.setWordWrap(role != "meta")
        self.body.setTextFormat(Qt.TextFormat.PlainText)
        self.body.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        if self._thinking:
            color = "color:#8aa397;"
        elif role == "meta":
            color = "color:#879b90; font-size:11.5px;"
        elif role == "notice":
            color = "color:#8a5a12;"
        else:
            color = "color:#233b31; font-size:13.5px; line-height:155%;"
        self.body.setStyleSheet(f"{color} background:transparent;")
        lay.addWidget(self.body)

        self.meta = None
        if role == "assistant":
            self.meta = QLabel("")
            self.meta.setObjectName("bubbleMeta")
            self.meta.hide()
            lay.addWidget(self.meta)

    def append_text(self, text: str):
        if not text:
            return
        if self._thinking:
            self._thinking = False
            self.body.setStyleSheet(
                "color:#233b31; background:transparent; font-size:13.5px; line-height:155%;")
            self.body.setText(text)
            self.raw_text = text
        else:
            self.body.setText(self.body.text() + text)
            self.raw_text += text
        if self.meta is not None and not self.meta.isVisible():
            self.meta.setText(now_hm())
            self.meta.show()

    def set_meta(self, text: str):
        """补齐这一轮的真实信息（比如调了哪些工具），别让脚注说假话。"""
        if self.meta is None or not text:
            return
        self.meta.setText(text)
        self.meta.show()

    def set_text(self, text: str):
        """整段替换内容。

        本地兜底（假不会替换）和覆盖校验（补漏项）都发生在流式输出之后，
        只追加不清空的话，用户看到的还是模型那句漏了东西的原文。
        """
        self.raw_text = text or ""
        if not self.raw_text:
            return
        self._thinking = False
        self.body.setTextFormat(Qt.TextFormat.PlainText)
        self.body.setText(self.raw_text)
        self.body.setStyleSheet(
            "color:#233b31; background:transparent; font-size:13.5px; line-height:155%;")

    def finish(self):
        """流结束后把 Markdown 排成富文本；流式阶段保持纯文本，避免反复重排。"""
        if self.role == "assistant" and self.raw_text.strip():
            self.body.setTextFormat(Qt.TextFormat.RichText)
            self.body.setText(render_markdown_html(self.raw_text))

    def mouseReleaseEvent(self, event):
        if (self.reminder_id and event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit(self.reminder_id)
        super().mouseReleaseEvent(event)

    def thinking(self) -> bool:
        return self._thinking


class ChatView(QScrollArea):
    """聊天区：不用 QTextBrowser 拼 HTML，改成可左右分列的气泡。"""

    suggest = pyqtSignal(str)
    reminder_clicked = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setObjectName("chatScroll")
        self.viewport().setAutoFillBackground(False)

        self.container = QWidget()
        self.container.setObjectName("chatBody")
        self.vbox = QVBoxLayout(self.container)
        self.vbox.setContentsMargins(2, 4, 2, 8)
        self.vbox.setSpacing(10)
        self.vbox.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setWidget(self.container)

        self._bubbles = []
        self._current = None
        self._last_assistant = None
        self._current_row = None
        self.samples = self._build_samples()
        self.vbox.addWidget(self.samples)

    def _build_samples(self) -> QWidget:
        """空对话时的 3 张示例问题卡；点击只填入输入框，不自动发送。"""
        box = QFrame()
        box.setObjectName("sampleBox")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)
        tip = QLabel("和 Andy 聊聊，试试这样问：")
        tip.setObjectName("muted")
        tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(tip)
        row = QHBoxLayout()
        row.setSpacing(8)
        for text in ("今天有什么安排", "帮我记件事", "上周复盘"):
            b = QPushButton(text)
            b.setObjectName("pill")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, t=text: self.suggest.emit(t))
            row.addWidget(b, 1)
        lay.addLayout(row)
        return box

    def _max_width(self, role: str) -> int:
        base = max(280, self.viewport().width())
        ratio = 0.68 if role == "user" else 0.82
        return int(base * ratio)

    def _apply_width(self, bubble: MessageBubble):
        base = max(280, self.viewport().width())
        maxw = self._max_width(bubble.role)
        bubble.setMaximumWidth(maxw)
        if bubble.role == "assistant":
            # 让 Andy 的气泡有稳定的阅读宽度，短句也不会缩成一条窄柱
            bubble.setMinimumWidth(min(maxw, max(300, int(base * 0.72))))
        elif bubble.role == "notice":
            # 提醒文字通常一行放得下，避免被挤成两行
            bubble.setMinimumWidth(min(maxw, 220))
        elif bubble.role == "meta":
            bubble.setMaximumWidth(maxw)

    def _add(self, role: str, text: str = "", reminder_id: int = 0) -> MessageBubble:
        bubble = MessageBubble(role, text, self.container, reminder_id=reminder_id)
        if role == "user":
            self.samples.hide()
        self._apply_width(bubble)
        row = QHBoxLayout()
        row.setSpacing(0)
        if role == "user":
            row.addStretch(1)
            row.addWidget(bubble)
        elif role in ("notice", "meta"):
            row.addStretch(1)
            row.addWidget(bubble)
            row.addStretch(1)
        else:
            row.addWidget(bubble)
            row.addStretch(1)
        self.vbox.addLayout(row)
        self._bubbles.append(bubble)
        if reminder_id:
            bubble.clicked.connect(self.reminder_clicked.emit)
        self._scroll_bottom()
        return bubble

    def add_user(self, text: str):
        self._add("user", text)

    def begin_assistant(self) -> MessageBubble:
        self.finish_assistant()
        self._current = self._add("assistant")
        self._last_assistant = self._current
        self._current_row = self.vbox.itemAt(self.vbox.count() - 1).layout()
        return self._current

    def append_assistant(self, text: str):
        if not text:
            return
        if self._current is None:
            self.begin_assistant()
        self._current.append_text(text)
        self._scroll_bottom()

    def add_assistant(self, text: str):
        self.begin_assistant()
        self.append_assistant(text)

    def add_notice(self, text: str, reminder_id: int = 0):
        return self._add("notice", text, reminder_id=reminder_id)

    def add_meta(self, text: str):
        return self._add("meta", text)

    def set_last_meta(self, text: str):
        """给最近一条 Andy 气泡补脚注（例如“调用了 overview_today”）。"""
        if self._last_assistant is not None:
            self._last_assistant.set_meta(text)

    def set_current_text(self, text: str):
        """用最终回复整段替换当前 Andy 气泡（流式内容被本地兜底改写时用）。"""
        if not text:
            return
        if self._current is None:
            self.begin_assistant()
        self._current.set_text(text)
        self._scroll_bottom()

    def plain_text(self) -> str:
        """给冒烟测试/日志用的纯文本快照，不是界面渲染路径。"""
        lines = []
        for bubble in list(self._bubbles):
            try:
                text = (bubble.raw_text or "").strip()
            except RuntimeError:
                continue
            if text:
                lines.append(text)
        return "\n".join(lines)

    def finish_assistant(self):
        if self._current is None:
            return
        if self._current.thinking():
            self._remove_current()
        else:
            self._current.finish()
        self._current = None
        self._current_row = None
        self._scroll_bottom()

    def _remove_current(self):
        if self._current_row is not None:
            self.vbox.removeItem(self._current_row)
        if self._current is not None:
            self._current.setParent(None)
            self._current.deleteLater()
        self._scroll_bottom()

    def _scroll_bottom(self):
        QTimer.singleShot(
            0, lambda: self.verticalScrollBar().setValue(
                self.verticalScrollBar().maximum()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for bubble in list(self._bubbles):
            try:
                self._apply_width(bubble)
            except RuntimeError:
                pass


# ============ 记忆面板 ============

class MemoryDialog(QDialog):
    """手动纠正一条记忆：内容、类别、置信度。"""

    def __init__(self, fact: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑记忆")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.block_box = QComboBox()
        for key in memory.MEMORY_BLOCKS:
            self.block_box.addItem(memory.BLOCK_LABELS[key], key)
        idx = self.block_box.findData(fact.get("block", "human"))
        self.block_box.setCurrentIndex(max(0, idx))
        form.addRow("记忆类别", self.block_box)

        self.object_edit = QTextEdit()
        self.object_edit.setPlainText(fact.get("object", ""))
        self.object_edit.setFixedHeight(84)
        form.addRow("记忆内容", self.object_edit)

        self.conf_box = QDoubleSpinBox()
        self.conf_box.setRange(0.10, 1.00)
        self.conf_box.setSingleStep(0.05)
        self.conf_box.setDecimals(2)
        self.conf_box.setValue(float(fact.get("confidence", 0.8)))
        form.addRow("置信度", self.conf_box)
        lay.addLayout(form)

        hint = QLabel("修改后会保留旧值历史；停用不会删除内容。")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def values(self) -> dict:
        return {
            "object": self.object_edit.toPlainText().strip(),
            "block": self.block_box.currentData(),
            "confidence": self.conf_box.value(),
        }


class MemoryPage(QWidget):
    changed = pyqtSignal()
    ask_chat = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        filt = QHBoxLayout()
        self.block_box = QComboBox()
        self.block_box.addItem("全部类别", None)
        for key in memory.MEMORY_BLOCKS:
            self.block_box.addItem(memory.BLOCK_LABELS[key], key)
        self.block_box.currentIndexChanged.connect(lambda _: self.refresh())
        filt.addWidget(self.block_box)

        self.status_box = QComboBox()
        for label, value in (("全部状态", "all"), ("有效", "active"),
                             ("已停用", "disabled"), ("已被替代", "superseded")):
            self.status_box.addItem(label, value)
        self.status_box.currentIndexChanged.connect(lambda _: self.refresh())
        filt.addWidget(self.status_box)
        filt.addStretch(1)
        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.refresh)
        filt.addWidget(refresh_btn)
        lay.addLayout(filt)

        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        lay.addWidget(self.count_label)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["内容", "类别", "来源·置信", "更新时间", "状态"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 72)
        self.table.setColumnWidth(2, 112)
        self.table.setColumnWidth(3, 100)
        self.table.setColumnWidth(4, 72)
        self.table.doubleClicked.connect(lambda _: self.edit_memory())
        apply_table_style(self.table)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.empty = EmptyState(
            "这里还没有记忆。跟 Andy 多聊几句，它会自动记下你的偏好与项目进展。",
            "去对话", lambda: self.ask_chat.emit(""), icon="memory")
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack, 1)

        row = QHBoxLayout()
        for text, slot, name in (
            ("编辑", self.edit_memory, ""),
            ("停用/启用", self.toggle_status, ""),
            ("历史", self.show_history, ""),
            ("删除", self.delete_memory, "danger"),
        ):
            b = QPushButton(text)
            if name:
                b.setObjectName(name)
            b.clicked.connect(slot)
            row.addWidget(b)
        lay.addLayout(row)

        self.refresh()

    def refresh(self):
        block = self.block_box.currentData()
        status = self.status_box.currentData()
        rows = memory.list_memory(block=block, status=status, limit=300)
        self.table.setRowCount(len(rows))
        colors = {"active": "#2f7d62", "disabled": "#8a8f8b", "superseded": "#b45309"}
        status_labels = {"active": "有效", "disabled": "已停用", "superseded": "已被替代"}
        for i, r in enumerate(rows):
            item = QTableWidgetItem(r["object"])
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            self.table.setItem(i, 0, item)
            self.table.setItem(i, 1, QTableWidgetItem(
                memory.BLOCK_LABELS.get(r.get("block"), "其他")))
            self.table.setItem(i, 2, QTableWidgetItem(
                f"{memory.SOURCE_LABELS.get(r.get('source'), r.get('source') or '-')} "
                f"· {float(r.get('confidence') or 0):.2f}"))
            self.table.setItem(i, 3, QTableWidgetItem(
                (r.get("updated_at") or "")[5:16].replace("T", " ")))
            st = QTableWidgetItem(status_labels.get(r.get("status"), r.get("status") or "-"))
            st.setForeground(QColor(colors.get(r.get("status"), "#333333")))
            self.table.setItem(i, 4, st)

        stats = memory.memory_stats()
        active = sum(v["active"] for v in stats.values())
        disabled = sum(v["disabled"] for v in stats.values())
        superseded = sum(v["superseded"] for v in stats.values())
        self.count_label.setText(
            f"有效 {active} 条 · 停用 {disabled} 条 · 历史替代 {superseded} 条")
        self.stack.setCurrentWidget(self.empty if not rows else self.table)
        apply_tooltips(self.table)

    def current_id(self):
        r = self.table.currentRow()
        if r < 0:
            return None
        item = self.table.item(r, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def edit_memory(self):
        fid = self.current_id()
        if not fid:
            QMessageBox.information(self, "提示", "先选中一条记忆")
            return
        fact = memory.get_memory(fid)
        if not fact:
            return
        dlg = MemoryDialog(fact, parent=self)
        if dlg.exec():
            values = dlg.values()
            r = memory.update_memory(fid, **values)
            if not r.get("ok"):
                notify(self, f"没改成 · {r.get('error') or '未知错误'}", "err")
                return
            self.refresh()
            self.changed.emit()
            notify(self, "已保存 · 记忆已更新", "ok")

    def toggle_status(self):
        fid = self.current_id()
        if not fid:
            QMessageBox.information(self, "提示", "先选中一条记忆")
            return
        fact = memory.get_memory(fid)
        if not fact:
            return
        if fact["status"] == "superseded":
            QMessageBox.information(self, "提示", "这条已被新记忆替代，不能直接启用。")
            return
        target = "disabled" if fact["status"] == "active" else "active"
        memory.set_memory_status(fid, target)
        self.refresh()
        self.changed.emit()
        notify(self, "已停用 · 不再参与上下文" if target == "disabled"
               else "已启用 · 重新参与上下文", "info")

    def show_history(self):
        fid = self.current_id()
        if not fid:
            return
        revs = memory.memory_revisions(fid)
        if not revs:
            QMessageBox.information(self, "历史", "这条记忆还没有修改记录。")
            return
        lines = [f"{r['changed_at']}  {r['old_object'] or '—'} → {r['new_object']}"
                 f"（{r['reason']}）" for r in revs]
        QMessageBox.information(self, "记忆历史", "\n".join(lines[:12]))

    def delete_memory(self):
        fid = self.current_id()
        if not fid:
            return
        fact = memory.get_memory(fid)
        if not fact:
            return
        if QMessageBox.question(
                self, "删除记忆",
                f"确定永久删除「{fact['object']}」？\n如果只是不想再用，建议选“停用”。"
        ) == QMessageBox.StandardButton.Yes:
            memory.delete_memory(fid)
            self.refresh()
            self.changed.emit()
            notify(self, "已删除 · 记忆", "info")


# ============ 知识空间 ============

class KnowledgePage(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        row = QHBoxLayout()
        self.space_box = QComboBox()
        for s in rag.KNOWLEDGE_SPACES:
            self.space_box.addItem(s, s)
        self.space_box.currentIndexChanged.connect(lambda _: self.refresh())
        row.addWidget(QLabel("空间"))
        row.addWidget(self.space_box)
        row.addStretch(1)
        import_btn = QPushButton("导入文档")
        import_btn.setObjectName("primary")
        import_btn.clicked.connect(self.import_docs)
        row.addWidget(import_btn)
        lay.addLayout(row)

        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        lay.addWidget(self.count_label)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["文档", "空间", "片段", "导入时间"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 58)
        self.table.setColumnWidth(2, 52)
        self.table.setColumnWidth(3, 112)
        self.table.doubleClicked.connect(lambda _: self.show_doc())
        apply_table_style(self.table)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.empty = EmptyState(
            "这个空间还没有文档。选好空间后导入 PDF / DOCX / MD / TXT。",
            "导入文档", self.import_docs, icon="knowledge")
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack, 1)

        buttons = QHBoxLayout()
        view_btn = QPushButton("查看片段")
        view_btn.clicked.connect(self.show_doc)
        buttons.addWidget(view_btn)
        del_btn = QPushButton("删除文档")
        del_btn.setObjectName("danger")
        del_btn.clicked.connect(self.delete_doc)
        buttons.addWidget(del_btn)
        buttons.addStretch(1)
        lay.addLayout(buttons)

        hint = QLabel("支持 PDF / DOCX / MD / TXT；同一空间重复文件不会重复入库。")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.refresh()

    def refresh(self):
        space = self.space_box.currentData()
        rows = rag.list_docs(space)
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            item = QTableWidgetItem(r["title"])
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            item.setToolTip(r.get("filename") or "")
            self.table.setItem(i, 0, item)
            self.table.setItem(i, 1, QTableWidgetItem(r["space"]))
            self.table.setItem(i, 2, QTableWidgetItem(str(r["chunks"])))
            self.table.setItem(i, 3, QTableWidgetItem(
                (r["updated_at"] or "")[5:16].replace("T", " ")))
        stats = rag.knowledge_stats()
        spaces = " · ".join(f"{k} {v}" for k, v in stats["spaces"].items())
        self.count_label.setText(
            f"共 {stats['docs']} 份文档 / {stats['chunks']} 个片段　{spaces}")
        self.stack.setCurrentWidget(self.empty if not rows else self.table)
        apply_tooltips(self.table)

    def current_id(self):
        r = self.table.currentRow()
        if r < 0:
            return None
        item = self.table.item(r, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def import_docs(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "导入知识文档", "",
            "文档 (*.pdf *.docx *.md *.txt);;所有文件 (*)")
        if not files:
            return
        space = self.space_box.currentData()
        added, skipped, errors = 0, 0, []
        for f in files:
            r = rag.import_file(f, space=space)
            if not r.get("ok"):
                errors.append(f"{os.path.basename(f)}：{r.get('error')}")
            elif r.get("action") in ("created", "updated"):
                added += 1
            else:
                skipped += 1
        self.refresh()
        self.changed.emit()
        msg = f"新增/更新 {added} 份 · 跳过重复 {skipped} 份"
        if errors:
            notify(self, f"导入有 {len(errors)} 个失败", "err", 4000)
            QMessageBox.warning(self, "知识空间", msg + "\n\n" + "\n".join(errors[:5]))
        else:
            notify(self, msg, "ok")

    def show_doc(self):
        did = self.current_id()
        if not did:
            return
        chunks = rag.get_chunks(did, limit=8)
        text = "\n\n".join(f"#{c['seq']} {c['text'][:300]}" for c in chunks)
        QMessageBox.information(self, "文档片段", text or "没有可读片段")

    def delete_doc(self):
        did = self.current_id()
        if not did:
            return
        if QMessageBox.question(self, "删除文档", "删除这份文档及其所有片段？") \
                == QMessageBox.StandardButton.Yes:
            rag.delete_doc(did)
            self.refresh()
            self.changed.emit()
            notify(self, "已删除 · 文档及其片段", "info")


# ============ 例程预览 ============

class RoutineDialog(QDialog):
    """例程先预览：不弹系统通知、不朗读，用户收下才进对话"""

    def __init__(self, result: dict, parent=None):
        super().__init__(parent)
        self.result = result
        self.taken = False
        self.setWindowTitle(f"例程预览 · {result.get('title') or result.get('name', '')}")
        self.resize(460, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(8)
        head = QLabel("先给你看预览，确认后再收进对话")
        head.setObjectName("muted")
        lay.addWidget(head)
        body = QTextBrowser()
        body.setObjectName("preview")
        body.setOpenExternalLinks(True)
        body.setMarkdown(result.get("text") or "")
        lay.addWidget(body, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        later = QPushButton("稍后再看")
        later.setObjectName("ghost")
        later.clicked.connect(self.reject)
        take = QPushButton("收下")
        take.setObjectName("primary")
        take.clicked.connect(self._take)
        row.addWidget(later)
        row.addWidget(take)
        lay.addLayout(row)

    def _take(self):
        self.taken = True
        self.accept()


# ============ 能力管理面板（P3-3）============

class CapabilityPage(QWidget):
    """本地工具箱：MCP / 技能包 / 配方 / 插件 + 最近审计；不是应用商店"""

    changed = pyqtSignal()
    TYPE_LABELS = {"mcp": "MCP 服务", "skill": "技能包",
                   "recipe": "配方", "plugin": "插件"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(6)

        head = QHBoxLayout()
        title = QLabel("能力目录")
        title.setObjectName("h2")
        head.addWidget(title)
        self.path_label = QLabel(CAPABILITIES_DIR)
        self.path_label.setObjectName("muted")
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        head.addWidget(self.path_label, 1)
        lay.addLayout(head)

        row = QHBoxLayout()
        for text, fn in (("刷新", self.refresh), ("启用/禁用", self.toggle),
                         ("读取技能", self.view_skill), ("打开目录", self.open_dir)):
            b = QPushButton(text)
            b.setObjectName("ghost")
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        self.mode_label = QLabel("")
        self.mode_label.setObjectName("muted")
        row.addWidget(self.mode_label)
        lay.addLayout(row)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["类型", "名称", "说明/版本", "权限", "状态", "错误"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        apply_table_style(self.table)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.empty = EmptyState(
            "还没有可用的能力项。点「刷新」重扫，或把技能包放进 capabilities 目录。",
            "刷新", self.refresh, icon="star")
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack, 3)

        audit_head = QHBoxLayout()
        audit_title = QLabel("最近工具审计")
        audit_title.setObjectName("h2")
        audit_head.addWidget(audit_title)
        self.audit_stats = QLabel("")
        self.audit_stats.setObjectName("muted")
        audit_head.addWidget(self.audit_stats, 1)
        lay.addLayout(audit_head)

        self.audit_table = QTableWidget(0, 6)
        self.audit_table.setHorizontalHeaderLabels(["时间", "工具", "权限", "决定", "结果", "耗时"])
        self.audit_table.verticalHeader().setVisible(False)
        self.audit_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.audit_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.audit_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        apply_table_style(self.audit_table)
        lay.addWidget(self.audit_table, 2)
        self.refresh()

    def refresh(self):
        try:
            from core import mcp_client
            status = mcp_client.get_manager().status()
        except Exception:
            status = {}
        data = capabilities.scan(mcp_status=status)
        self._items = data.get("items", [])
        self.table.setRowCount(0)
        for item in self._items:
            row = self.table.rowCount()
            self.table.insertRow(row)
            kind = item.get("kind", "")
            perm = "写入" if item.get("allow_write") else (
                "只读" if kind == "mcp" else
                ("执行" if kind == "plugin" else "读取"))
            status_text = "启用" if item.get("enabled") else "停用"
            if kind == "plugin" and not item.get("compatible", True):
                status_text = "不兼容"
            desc = item.get("description") or item.get("title") or ""
            if item.get("schedule"):
                sched = item["schedule"]
                desc = f"{desc}（{sched.get('type')} {sched.get('at') or sched.get('every_minutes') or ''}）"
            cells = [self.TYPE_LABELS.get(kind, kind), item.get("name", ""),
                     status_text, str(item.get("error") or "")[:60]]
            for col, text in zip((0, 1, 4, 5), cells):
                cell = QTableWidgetItem(text)
                if col == 4:
                    cell.setForeground(QColor("#1f7a55") if item.get("enabled")
                                       else QColor("#a35b00"))
                self.table.setItem(row, col, cell)
            self.table.setCellWidget(row, 2, desc_cell(
                desc, item.get("version") or item.get("api_version") or ""))
            self.table.setCellWidget(row, 3, chip_cell(perm))
        counts = data.get("counts", {})
        self.mode_label.setText(
            f"MCP {counts.get('mcp', 0)} · 技能 {counts.get('skill', 0)} · "
            f"配方 {counts.get('recipe', 0)} · 插件 {counts.get('plugin', 0)}")
        self.stack.setCurrentWidget(self.empty if not self._items else self.table)
        apply_tooltips(self.table)
        self._refresh_audit()
        apply_tooltips(self.audit_table)

    def _refresh_audit(self):
        stats = audit.stats()
        by = stats.get("by_decision") or {}
        self.audit_stats.setText(
            f"共 {stats['total']} 条 · 自动 {by.get('allow', 0)} · "
            f"确认 {by.get('confirm', 0)} · 拒绝 {by.get('deny', 0)} · "
            f"未确认执行 {stats['unapproved_executed']}")
        rows = audit.recent(limit=15)
        self.audit_table.setRowCount(0)
        for row_data in rows:
            row = self.audit_table.rowCount()
            self.audit_table.insertRow(row)
            ok = row_data.get("ok")
            result = "成功" if ok == 1 else ("失败" if ok == 0 else "未执行")
            cells = [str(row_data.get("ts", ""))[5:16].replace("T", " "),
                     row_data.get("tool", ""),
                     permissions.label(row_data.get("permission", "")),
                     row_data.get("decision", ""),
                     result, f"{row_data.get('duration_ms') or 0}ms"]
            for col, text in enumerate(cells):
                cell = QTableWidgetItem(text)
                if col == 3 and row_data.get("decision") in ("deny", "missing"):
                    cell.setForeground(QColor("#b3261e"))
                self.audit_table.setItem(row, col, cell)

    def _current(self):
        row = self.table.currentRow()
        return self._items[row] if 0 <= row < len(self._items) else None

    def toggle(self):
        item = self._current()
        if not item:
            return
        kind, name = item.get("kind"), item.get("name")
        if kind == "mcp" and not item.get("configured"):
            QMessageBox.information(self, "无法启用", "这条是连接错误记录，不是可启停的服务。")
            return
        target = not bool(item.get("enabled"))
        capabilities.set_enabled(kind, name, target)
        self.refresh()
        notify(self, f"{'已启用' if target else '已停用'} · {name}", "info")

    def view_skill(self):
        item = self._current()
        if not item or item.get("kind") != "skill":
            QMessageBox.information(self, "提示", "先选中一条技能包。")
            return
        data = capabilities.read_skill(item.get("name"))
        if not data.get("ok"):
            QMessageBox.warning(self, "读取失败", data.get("error", ""))
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"技能包 · {data['name']}")
        dlg.resize(520, 460)
        lay = QVBoxLayout(dlg)
        view = QTextBrowser()
        view.setMarkdown(data.get("body") or "")
        lay.addWidget(view, 1)
        close = QPushButton("关闭")
        close.clicked.connect(dlg.accept)
        lay.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    def open_dir(self):
        try:
            os.startfile(CAPABILITIES_DIR)
        except Exception as e:
            QMessageBox.warning(self, "打开失败", str(e))


# ============ 主窗口 ============

class BaymaxWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        ensure_dirs()
        db.init_db()
        from core.profile import ensure_first_user, get_user_name
        ensure_first_user()
        self.user_name = get_user_name()

        self.setWindowTitle(f"{APP_NAME} · 学习 / 工作 / 生活")
        self.resize(1060, 700)

        self.bridge = SchedulerBridge()
        self.bridge.fired.connect(self._on_reminder)
        self.sched = scheduler.Scheduler(on_fire=lambda p: self.bridge.fired.emit(p))
        # 不在这里 start：启动瞬间补发的到期提醒会走 _on_reminder，
        # 而 settings/chat/提示条都还没建好，会 AttributeError。等界面就绪再启动。

        self.mcp_bridge = MCPConfirmBridge()
        self.mcp_bridge.ask.connect(self._on_mcp_confirm_request)
        try:
            from core import mcp_client
            mcp_client.set_confirm_callback(self._confirm_mcp)
        except Exception:
            pass

        # 权限闸门（P2-1）：写/执行/联网逐次确认；这里注册桌面弹窗
        self.approval_bridge = ApprovalBridge()
        self.approval_bridge.ask.connect(self._on_tool_confirm_request)
        permissions.set_confirm(self._confirm_tool)

        # 定时例程（P2-6）：后台线程检查，主线程弹预览
        self.routine_bridge = RoutineBridge()
        self.routine_bridge.preview.connect(self._on_routine_preview)
        self.routine_runner = routine.RoutineRunner(
            on_preview=lambda r: self.routine_bridge.preview.emit(r))
        self._routine_dialogs = []
        self.routine_runner.start()

        self.settings = QSettings("AndyDesk", "Andy")
        voice_enabled = self.settings.value("tts_enabled", voice.speaker.enabled, type=bool)
        voice.speaker.set_enabled(voice_enabled)
        saved_language = self.settings.value("language_mode", None, type=str)
        saved_voice = self.settings.value("voice_mode", "follow", type=str)
        if not saved_language:
            # 旧版只有一个 voice_mode：zh/en/auto/offline 或绑定的语种档
            old = saved_voice or "auto"
            if old == "offline":
                saved_language, saved_voice = "auto", "sapi"
            elif old in voice.LANGUAGE_ALIASES:
                saved_language = voice.LANGUAGE_ALIASES[old]
                saved_voice = "follow"
            elif old in voice.LANGUAGE_MODES:
                saved_language, saved_voice = old, "follow"
            else:
                saved_language, saved_voice = "auto", "follow"
        else:
            if saved_language == "offline":
                saved_language = "auto"
                saved_voice = "sapi"
            elif saved_language not in voice.LANGUAGE_MODES:
                saved_language = "auto"
            if saved_voice not in voice.VOICE_MODES:
                saved_voice = "follow"
            # 旧版语种和音色同名绑定：迁移成“同语种 + 跟随音色”
            if saved_voice == saved_language and saved_voice not in ("follow", "sapi"):
                saved_voice = "follow"
        voice.set_language_mode(saved_language)
        voice.set_voice_mode(saved_voice)
        if voice_enabled:
            voice.speaker.warmup()
        self._asr_worker = None
        self._asr_ignore_result = False
        self._asr_partial_text = ""
        self._streamed_chars = 0
        self._streamed_text = ""
        self._turn_error = ""
        self._turn_cancelled = False

        self._worker = None
        self._build_ui()
        self._refresh_all()
        self._greet()
        # 界面、设置、气泡都就绪后再起调度器，启动补发的提醒才不会打到半成品窗口
        self.sched.start()

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start(60_000)

    # ---- UI ----
    def _card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(39, 105, 82, 28))
        card.setGraphicsEffect(shadow)
        return card

    def _stat_card(self, caption: str, focus: bool = False):
        card = ClickableFrame()
        card.setObjectName("statFocus" if focus else "stat")
        card.setMinimumHeight(84)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)

        top = QHBoxLayout()
        top.setSpacing(4)
        cap = QLabel(caption)
        cap.setObjectName("statCaption")
        top.addWidget(cap)
        top.addStretch(1)
        if focus:
            tag = QLabel("当前焦点")
            tag.setObjectName("statFocusTag")
            top.addWidget(tag)
        lay.addLayout(top)

        row = QHBoxLayout()
        row.setSpacing(3)
        value = QLabel("0")
        value.setObjectName("statValue")
        unit = QLabel("项")
        unit.setObjectName("statUnit")
        row.addWidget(value)
        row.addWidget(unit, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        lay.addLayout(row)
        return card, value

    def _build_ui(self):
        central = QWidget()
        central.setObjectName("root")
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 14, 18, 16)
        root.setSpacing(12)

        # 顶部品牌栏
        header = QHBoxLayout()
        header.setSpacing(10)
        logo = QLabel("A")
        logo.setObjectName("logo")
        logo.setFixedSize(37, 37)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(logo)

        brand = QVBoxLayout()
        brand.setSpacing(0)
        name = QLabel(APP_NAME)
        name.setObjectName("appName")
        subtitle = QLabel("学习 · 工作 · 生活助手")
        subtitle.setObjectName("muted")
        brand.addWidget(name)
        brand.addWidget(subtitle)
        header.addLayout(brand)
        header.addStretch(1)
        settings_btn = QPushButton("设置")
        settings_btn.setObjectName("ghost")
        settings_btn.setToolTip("模型、API Key、数据目录与语音设置")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.clicked.connect(self._open_settings)
        header.addWidget(settings_btn)
        self.date_label = QLabel("")
        self.date_label.setObjectName("datePill")
        self.date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.date_label)
        root.addLayout(header)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        body.setHandleWidth(10)

        # 左：三线看板卡片
        left = self._card()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(16, 16, 16, 14)
        lv.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel("三线看板")
        title.setObjectName("h1")
        head.addWidget(title)
        if self.user_name:
            who = QLabel(f"服务对象：{self.user_name}")
            who.setObjectName("muted")
            head.addWidget(who)
        head.addStretch(1)
        lv.addLayout(head)

        stats = QHBoxLayout()
        stats.setSpacing(8)
        due_card, self.stat_due = self._stat_card("今日到期")
        doing_card, self.stat_doing = self._stat_card("进行中", focus=True)
        reminder_card, self.stat_reminders = self._stat_card("待提醒")
        due_card.setToolTip("查看今天到期和已逾期的任务")
        doing_card.setToolTip("查看所有进行中的任务")
        reminder_card.setToolTip("打开提醒页")
        due_card.clicked.connect(self._show_due_tasks)
        doing_card.clicked.connect(self._show_doing_tasks)
        reminder_card.clicked.connect(self._show_reminders)
        stats.addWidget(due_card, 1)
        stats.addWidget(doing_card, 1)
        stats.addWidget(reminder_card, 1)
        lv.addLayout(stats)

        self.status_label = QLabel("")
        self.status_label.setObjectName("hintline")
        self.status_label.setWordWrap(True)
        lv.addWidget(self.status_label)

        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(False)
        self.pages = {}
        for key, name_text in DOMAINS.items():
            page = TaskPage(key)
            page.changed.connect(self._refresh_all)
            self.pages[key] = page
            self.tabs.addTab(page, name_text)

        self.reminder_page = ReminderPage(self.sched)
        self.reminder_page.changed.connect(self._refresh_all)
        self.tabs.addTab(self.reminder_page, "提醒")

        self.memory_page = MemoryPage()
        self.memory_page.changed.connect(self._refresh_all)
        self.memory_page.ask_chat.connect(lambda _: self._focus_chat())
        self.tabs.addTab(self.memory_page, "记忆")

        self.knowledge_page = KnowledgePage()
        self.knowledge_page.changed.connect(self._refresh_all)
        self.tabs.addTab(self.knowledge_page, "知识")

        self.capability_page = CapabilityPage()
        self.tabs.addTab(self.capability_page, "能力")

        tab_icons = {"学习": "book", "工作": "work", "生活": "life", "提醒": "bell",
                     "记忆": "memory", "知识": "knowledge", "能力": "star"}
        self.tabs.setIconSize(QSize(14, 14))
        for i in range(self.tabs.count()):
            kind = tab_icons.get(self.tabs.tabText(i))
            if kind:
                self.tabs.setTabIcon(i, make_icon(kind, "#6b8a7c", 14))

        lv.addWidget(self.tabs, 1)

        done_row = QHBoxLayout()
        self.show_done = QCheckBox("显示已完成")
        self.show_done.toggled.connect(
            lambda v: [p.toggle_done(v) for p in self.pages.values()])
        done_row.addWidget(self.show_done)
        done_row.addStretch(1)
        tool_info = QLabel("function calling · 可扩展工具层")
        tool_info.setObjectName("muted")
        done_row.addWidget(tool_info)
        lv.addLayout(done_row)
        body.addWidget(left)

        # 右：对话卡片
        right = self._card()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(16, 16, 16, 14)
        rv.setSpacing(10)

        chat_head = QHBoxLayout()
        chat_title = QLabel(f"和 {APP_NAME} 说")
        chat_title.setObjectName("h1")
        chat_head.addWidget(chat_title)
        chat_head.addStretch(1)
        online = QLabel("● 在线 · 可调用工具")
        online.setObjectName("badge")
        online.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chat_head.addWidget(online)
        rv.addLayout(chat_head)

        self.chat = ChatView()
        self.chat.suggest.connect(self._fill_input)
        self.chat.reminder_clicked.connect(self._edit_reminder_by_id)
        rv.addWidget(self.chat, 1)

        # 工具进度条：正在查任务 / 正在写入 / 等待确认
        self.activity = ActivityLine()
        rv.addWidget(self.activity)

        quick = QHBoxLayout()
        quick.setSpacing(6)
        for text, payload in (("今日概览", "今天还有什么要紧的？"),
                              ("＋ 新建任务", "__new_task__"),
                              ("＋ 新建提醒", "__new_reminder__")):
            b = QPushButton(text)
            b.setObjectName("pill")
            b.clicked.connect(lambda _=False, p=payload: self._quick(p))
            quick.addWidget(b)
        quick.addStretch(1)
        rv.addLayout(quick)

        composer = QFrame()
        composer.setObjectName("composer")
        input_row = QHBoxLayout(composer)
        input_row.setContentsMargins(10, 6, 8, 6)
        input_row.setSpacing(4)
        self.input = QLineEdit()
        self.input.setObjectName("chatInput")
        self.input.setPlaceholderText("说说要做的事，例如：明早八点提醒我")
        self.input.setMinimumHeight(38)
        self.input.returnPressed.connect(self.send)
        self.asr_btn = IconButton(
            "mic", "语音输入：点一下开始，再点一下停止；识别结果填入输入框，按回车发送",
            checkable=True)
        self.asr_btn.clicked.connect(self._toggle_asr)
        self.voice_check = IconButton(
            "speaker", "朗读 Andy 的回复", checkable=True)
        self.voice_check.setChecked(voice.speaker.enabled)
        self.voice_check.set_icon_color("#2f7d62" if voice.speaker.enabled else "#4d675a")
        self.voice_check.toggled.connect(self._toggle_voice)
        self.voice_btn = IconButton("globe", voice.summary_label())
        self.voice_btn.clicked.connect(self._choose_voice)
        self.send_btn = QPushButton("发送")
        self.send_btn.setObjectName("primary")
        self.send_btn.setFixedWidth(62)
        self.send_btn.clicked.connect(self.send)
        self.stop_btn = IconButton("stop", "中止本轮生成，已经出来的文字会保留",
                                   color="#b3261e")
        self.stop_btn.clicked.connect(self._stop_generation)
        self.stop_btn.hide()
        input_row.addWidget(self.input, 1)
        input_row.addWidget(self.asr_btn)
        input_row.addWidget(self.voice_check)
        input_row.addWidget(self.voice_btn)
        input_row.addWidget(self.stop_btn)
        input_row.addWidget(self.send_btn)
        rv.addWidget(composer)

        hint = QLabel("Enter 发送 · 需要写入数据时 Andy 会先向你确认")
        hint.setObjectName("muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rv.addWidget(hint)
        body.addWidget(right)

        body.setSizes([450, 574])
        root.addWidget(body, 1)
        self.setCentralWidget(central)

        # 浮动提示条：浅色三态 Toast，底部居中，2 秒淡出
        self.toast = QLabel("", self)
        self.toast.setObjectName("toast")
        self.toast.setProperty("kind", "info")
        self.toast.setWordWrap(True)
        self.toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toast.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._hide_toast)
        self._toast_fx = QGraphicsOpacityEffect(self.toast)
        self._toast_fx.setOpacity(1.0)
        self.toast.setGraphicsEffect(self._toast_fx)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.toast.setGeometry(max(20, self.width() - 400),
                               max(20, self.height() - 146), 380, 44)

    # ---- Toast ----
    def _toast(self, text: str, kind: str = "ok", ms: int = 2000):
        """浅色三态提示：成功/失败/信息；失败也不再用弹窗打断。"""
        self.toast.setProperty("kind", kind)
        self.toast.setText(text)
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self.toast.adjustSize()
        w = min(460, max(240, self.toast.sizeHint().width() + 28))
        self.toast.setGeometry(max(20, self.width() - w - 20),
                               max(20, self.height() - 146), w, 44)
        self._toast_fx.setOpacity(1.0)
        self.toast.show()
        self.toast.raise_()
        self._toast_timer.start(ms)

    def _hide_toast(self):
        self._fade_toast()

    def _fade_toast(self, step: int = 0):
        if not self.toast.isVisible():
            return
        opacity = max(0.0, 1.0 - step * 0.2)
        self._toast_fx.setOpacity(opacity)
        if opacity <= 0:
            self.toast.hide()
            self._toast_fx.setOpacity(1.0)
            return
        QTimer.singleShot(40, lambda: self._fade_toast(step + 1))

    # ---- 数据刷新 ----
    def _refresh_all(self):
        for p in self.pages.values():
            p.refresh()
        self.reminder_page.refresh()
        self.memory_page.refresh()
        self.knowledge_page.refresh()
        self.capability_page.refresh()
        self._refresh_status()

    def _refresh_status(self):
        ov = tasks.today_overview()
        today = datetime.now()
        weekdays = "一二三四五六日"
        self.date_label.setText(
            f"{today.year}年{today.month}月{today.day}日 "
            f"星期{weekdays[today.weekday()]}")
        self.stat_due.setText(str(ov["due_today"]))
        self.stat_doing.setText(str(ov["doing"]))
        self.stat_reminders.setText(str(ov["reminders_today"]))
        if ov["overdue"]:
            self.status_label.setText(
                f"今天到期 {ov['due_today']} 项，逾期 {ov['overdue']} 项；"
                f"先挑一件动工。")
        elif ov["due_today"]:
            self.status_label.setText(
                f"今天到期 {ov['due_today']} 项；先挑一件动工。")
        elif ov["doing"]:
            self.status_label.setText(
                f"正在进行 {ov['doing']} 项，今天没有到期或逾期。")
        else:
            self.status_label.setText(
                "今天没有压着的事，点“＋ 新建任务”记一笔。")

    # ---- 统计卡联动 ----
    def _show_due_tasks(self):
        today = datetime.now().strftime("%Y-%m-%d")
        rows = [t for t in tasks.list_tasks(include_done=False, limit=200)
                if t.get("due_at") and t["due_at"][:10] <= today]
        rows.sort(key=lambda t: t.get("due_at") or "")
        if not rows:
            self._toast("今天没有到期或逾期的任务", "info")
            return
        dlg = TaskOverviewDialog(f"今日到期 / 逾期 · {len(rows)} 项", rows, self)
        if dlg.exec():
            self._open_task(dlg.selected_id())

    def _show_doing_tasks(self):
        rows = [t for t in tasks.list_tasks(include_done=False, limit=200)
                if t.get("status") == "doing"]
        if not rows:
            self._toast("现在没有进行中的任务", "info")
            return
        dlg = TaskOverviewDialog(f"进行中 · {len(rows)} 项", rows, self)
        if dlg.exec():
            self._open_task(dlg.selected_id())

    def _show_reminders(self):
        self.tabs.setCurrentWidget(self.reminder_page)
        self.reminder_page.list.setFocus()

    def _open_task(self, task_id):
        if not task_id:
            return
        task = tasks.get_task(task_id)
        if not task:
            return
        page = self.pages.get(task.get("domain")) or self.pages.get("life")
        if not page:
            return
        self.tabs.setCurrentWidget(page)
        page.refresh()
        page.select_task(task_id)

    def _open_settings(self):
        from desktop.wizard import SetupWizard
        dlg = SetupWizard(self)
        if dlg.exec():
            self._toast("配置已保存 · 若改了模型或 Key，重启 Andy 后完全生效", "ok", 4000)

    # ---- 对话 ----
    def _greet(self):
        ov = tasks.today_overview()
        who = f"{self.user_name}，" if self.user_name else ""
        who_en = f"{self.user_name}, " if self.user_name else ""
        mode = voice.current_language_mode()
        if mode.startswith("en-"):
            if ov["overdue"] or ov["due_today"]:
                text = (f"{who_en}you have {ov['due_today']} due today and "
                        f"{ov['overdue']} overdue. Pick one and start; I'll watch the rest.")
            else:
                text = (f"{who_en}I'm here. Nothing is pressing today. "
                        "Tell me what to remember or set a reminder.")
        elif mode == "zh-TW":
            if ov["overdue"] or ov["due_today"]:
                text = (f"{who}今天到期 {ov['due_today']} 項，逾期 {ov['overdue']} 項。"
                        "先挑一件動工，我幫你盯著剩下的。")
            else:
                text = f"{who}我在。今天沒有壓著的事，想記點什麼、設個提醒，直接說。"
        elif ov["overdue"] or ov["due_today"]:
            text = (f"{who}今天到期 {ov['due_today']} 项，逾期 {ov['overdue']} 项。"
                    f"先挑一件动手，我帮你盯着剩下的。")
        else:
            text = f"{who}我在。今天没压着的事，想记点什么、设个提醒，直接说。"
        self.chat.add_assistant(text)

    def _append_user(self, text: str):
        self.chat.add_user(text)

    def _quick(self, payload: str):
        if payload == "__new_task__":
            page = self.pages.get("life")
            self.tabs.setCurrentWidget(page)
            page.new_task()
        elif payload == "__new_reminder__":
            self.tabs.setCurrentWidget(self.reminder_page)
            self.reminder_page.new_reminder()
        else:
            self.input.setText(payload)
            self.send()

    def _fill_input(self, text: str):
        """示例问题卡只填入输入框，不自动发送。"""
        self.input.setText(text)
        self.input.setFocus()

    def _focus_chat(self):
        self.input.setFocus()

    def send(self):
        text = self.input.text().strip()
        if not text:
            return
        if self._worker and self._worker.isRunning():
            return
        if self._asr_worker and self._asr_worker.isRunning():
            # 发送时只停录音，丢弃这次 ASR 的迟到结果，避免把文字又写回输入框
            self._asr_ignore_result = True
            self._asr_worker.stop()
            self._set_asr_state("结束中…", enabled=False)
        if voice.speaker.enabled:
            voice.speaker.stop()
        self._streamed_chars = 0
        self._streamed_text = ""
        self._turn_error = ""
        self._turn_cancelled = False
        self.input.clear()
        self._append_user(text)
        self.chat.begin_assistant()
        self.send_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.stop_btn.show()
        self.input.setEnabled(False)

        self._worker = ChatWorker(text, self)
        self._worker.event.connect(self._on_agent_event)
        self._worker.start()

    def _stop_generation(self):
        if not (self._worker and self._worker.isRunning()):
            return
        self._worker.stop()
        self.stop_btn.setEnabled(False)
        self._set_activity("正在停止生成…")
        if voice.speaker.enabled:
            voice.speaker.stop()

    def _set_activity(self, text: str):
        self.activity.set_text(text)

    @staticmethod
    def _tool_activity(name: str) -> str:
        if name.startswith("mcp__"):
            return "正在调用外部工具…"
        if name in ("task_list", "overview_today"):
            return "正在查任务…"
        if name == "reminder_list":
            return "正在查提醒…"
        if name in ("task_create", "task_update", "task_breakdown"):
            return "正在写入任务…"
        if name == "reminder_create":
            return "正在写入提醒…"
        if name == "memory_save":
            return "正在记住这条信息…"
        if name == "web_fetch":
            return "正在只读打开网页…"
        if name.startswith("desktop_"):
            return "正在操作本机…"
        if name == "routine_run":
            return "正在准备例程预览…"
        if name == "skill_read":
            return "正在读技能包…"
        return "正在执行…"

    def _on_agent_event(self, event: dict):
        kind = event.get("type")
        if kind == "text_delta":
            self._on_chunk(event.get("text", ""))
        elif kind == "tool_start":
            self._set_activity(self._tool_activity(event.get("name", "")))
        elif kind == "approval_request":
            name = event.get("name", "")
            level = event.get("level_label") or event.get("permission") or ""
            if level and level not in ("读取", "read"):
                self._set_activity(f"等待你确认：{name}（{level}）")
                self.chat.add_meta(f"需要确认：{name} · {level}")
        elif kind == "tool_result":
            if event.get("ok") is False:
                self.chat.add_notice(
                    f"⚠ {event.get('name', '工具')} 失败：{event.get('error') or '未知原因'}")
            self._set_activity("正在处理工具结果…")
        elif kind == "error":
            self._turn_error = event.get("message") or "未知错误"
        elif kind == "done":
            self._finish_turn(event)

    def _finish_turn(self, event: dict):
        reply = (event.get("reply") or "").strip()
        error = event.get("error") or self._turn_error
        cancelled = bool(event.get("cancelled"))
        self._turn_cancelled = cancelled
        if reply and not error and not cancelled:
            if not self._streamed_chars:
                # 硬拦截/直接返回，不经过流式分片
                self._on_chunk(reply)
            elif reply.strip() != self._streamed_text.strip():
                # 本地兜底或覆盖校验改写了回复：整段替换。
                # 只追加不清空的话，界面还停在模型那句漏了条目的原文上。
                self.chat.set_current_text(reply)
        self.chat.finish_assistant()
        if event.get("tools_called"):
            names = list(dict.fromkeys(event["tools_called"]))
            shown = "、".join(names)
            if len(shown) > 36:
                shown = f"{len(names)} 个工具"
            self.chat.set_last_meta(f"{now_hm()} · 调用了 {shown}")
        self._set_activity("")
        self.stop_btn.hide()
        self.send_btn.setEnabled(True)
        self.input.setEnabled(True)
        self.input.setFocus()
        if event.get("tools_called"):
            self._refresh_all()
        if error:
            self.chat.add_notice(f"⚠ {str(error)[:200]}")
        elif cancelled:
            self.chat.add_notice("已停止生成。")
        if reply and not error and not cancelled and voice.speaker.enabled:
            # 整段回复合成一次，避免流式逐句拼接造成的断续和重复起播
            voice.speaker.speak(reply)

    def _on_chunk(self, text: str):
        if not text:
            return
        self.chat.append_assistant(text)
        self._streamed_chars += len(text)
        self._streamed_text += text

    # ---- 语音输入（ASR） ----
    def _set_asr_state(self, tip: str, enabled: bool = True,
                       listening: bool = False):
        """图标按钮没有文字，状态靠提示、颜色和按下态表达。"""
        self.asr_btn.setToolTip(tip)
        self.asr_btn.setEnabled(enabled)
        self.asr_btn.setChecked(listening)
        self.asr_btn.set_icon_color(
            "#b3261e" if listening else ("#4d675a" if enabled else "#a9b8b0"))

    def _toggle_asr(self):
        if self._asr_worker and self._asr_worker.isRunning():
            self._asr_worker.stop()
            self._set_asr_state("结束中…", enabled=False)
            return
        ok, reason = asr.model_available()
        if not ok:
            QMessageBox.warning(
                self, "语音输入不可用",
                f"{reason}\n\n请把 Vosk 中文模型放到 models/vosk-model-small-cn-0.22，"
                "或在 .env 里用 ASR_MODEL_DIR 指定目录。",
            )
            return
        if self._worker and self._worker.isRunning():
            return
        voice.speaker.stop()
        self._asr_ignore_result = False
        self._asr_partial_text = ""
        self._asr_worker = ASRWorker(self)
        self._asr_worker.partial.connect(self._on_asr_partial)
        self._asr_worker.done.connect(self._on_asr_done)
        self._asr_worker.error.connect(self._on_asr_error)
        self._asr_worker.state.connect(self._on_asr_state)
        self._asr_worker.finished.connect(self._on_asr_finished)
        self._set_asr_state("准备中…", enabled=False)
        self._asr_worker.start()

    def _on_asr_state(self, state: str):
        if self._asr_ignore_result:
            return
        if state == "loading":
            self._set_asr_state("准备中…", enabled=False)
        elif state == "listening":
            self._set_asr_state("停止录音", enabled=True, listening=True)
            self.input.setPlaceholderText("正在听…… 说完再点一下麦克风")

    def _on_asr_partial(self, text: str):
        if self._asr_ignore_result:
            return
        if self._asr_worker and self._asr_worker.isRunning() and text:
            self._asr_partial_text = text
            self.input.setText(text)
            self.input.setCursorPosition(len(text))

    def _on_asr_done(self, text: str):
        if self._asr_ignore_result:
            return
        text = (text or "").strip()
        if text:
            self.input.setText(text)
            self.input.setFocus()
            self.input.setCursorPosition(len(text))
        else:
            # 只有输入框里仍是这次语音的临时结果时才清空，避免误删手动输入
            if self._asr_partial_text and \
                    self.input.text().strip() == self._asr_partial_text.strip():
                self.input.clear()
            self.input.setPlaceholderText("没听清，点一下麦克风再试一次")

    def _on_asr_error(self, message: str):
        if self._asr_ignore_result:
            return
        QMessageBox.warning(self, "语音输入失败", message)

    def _on_asr_finished(self):
        self._asr_ignore_result = False
        self._asr_partial_text = ""
        self._asr_worker = None
        self._set_asr_state("语音输入：点一下开始，再点一下停止")
        self.input.setPlaceholderText("说说要做的事，例如：明早八点提醒我")

    # ---- 语音 ----
    def _choose_voice(self):
        dlg = VoiceDialog(voice.current_language_mode(), voice.current_voice_mode(), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        lang_mode = voice.set_language_mode(dlg.language_mode())
        voice_mode = voice.set_voice_mode(dlg.voice_mode())
        self.settings.setValue("language_mode", lang_mode)
        self.settings.setValue("voice_mode", voice_mode)
        self.voice_btn.setToolTip(voice.summary_label())
        if voice.speaker.enabled:
            voice.speaker.speak(voice.sample_text())

    def _toggle_voice(self, on: bool):
        voice.speaker.set_enabled(on)
        self.settings.setValue("tts_enabled", bool(on))
        self.voice_check.set_icon_color("#2f7d62" if on else "#4d675a")
        if on:
            voice.speaker.warmup()
            voice.speaker.speak(voice.sample_text())

    # ---- MCP 写入确认（后台线程 → 主线程）----
    def _confirm_tool(self, tool: str, level: str, args: dict) -> bool:
        """权限闸门回调：必须在主线程弹窗，否则 QMessageBox 会崩"""
        if threading.current_thread() is threading.main_thread():
            return self._ask_tool_confirm(tool, level, args)
        event = threading.Event()
        box = {}
        self.approval_bridge.ask.emit(tool, level, dict(args or {}), event, box)
        event.wait(60)
        return bool(box.get("ok"))

    def _on_tool_confirm_request(self, tool, level, args, event, box):
        try:
            box["ok"] = self._ask_tool_confirm(tool, level, args)
        finally:
            event.set()

    def _ask_tool_confirm(self, tool: str, level: str, args: dict) -> bool:
        detail = json.dumps(audit.redact(args or {}), ensure_ascii=False)
        if len(detail) > 400:
            detail = detail[:400] + "…"
        return PermissionDialog.ask(
            self, tool, level, permissions.label(level), detail,
            subtitle="本次操作会写入你的数据，需要你点头")

    def _confirm_mcp(self, server: str, tool: str, args: dict) -> bool:
        if threading.current_thread() is threading.main_thread():
            return self._ask_mcp_confirm(server, tool, args)
        event = threading.Event()
        box = {}
        self.mcp_bridge.ask.emit(server, tool, dict(args or {}), event, box)
        event.wait(30)
        return bool(box.get("ok"))

    def _on_mcp_confirm_request(self, server, tool, args, event, box):
        try:
            box["ok"] = self._ask_mcp_confirm(server, tool, args)
        finally:
            event.set()

    def _ask_mcp_confirm(self, server: str, tool: str, args: dict) -> bool:
        detail = json.dumps(audit.redact(args or {}), ensure_ascii=False)
        if len(detail) > 300:
            detail = detail[:300] + "…"
        return PermissionDialog.ask(
            self, tool, "write_local", "写入 · 需确认", detail,
            subtitle=f"MCP 服务「{server}」请求执行写入工具")

    def _on_routine_preview(self, result: dict):
        """例程到点：先弹预览，不朗读、不打断当前对话"""
        if not result or not result.get("ok"):
            return
        if self._worker and self._worker.isRunning():
            # 正在对话时只放到待办，不叠弹窗
            self._pending_routines = getattr(self, "_pending_routines", [])
            self._pending_routines.append(result)
            return
        dlg = RoutineDialog(result, self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.finished.connect(lambda _code, d=dlg, r=result: self._routine_finished(d, r))
        self._routine_dialogs.append(dlg)
        dlg.show()

    def _routine_finished(self, dlg, result):
        if dlg.taken:
            self.chat.add_assistant(f"【{result.get('title')}】\n{result.get('text')}")
            self._refresh_all()
        try:
            self._routine_dialogs.remove(dlg)
        except ValueError:
            pass

    def _on_done(self, res: dict):
        """兼容旧调用：统一走 done 事件收尾。"""
        self._finish_turn(res)

    # ---- 提醒回调（调度器线程 -> Qt 主线程）----
    def _on_reminder(self, payload: dict):
        content = payload.get("content", "")
        prefix = "补发" if payload.get("type") == "catch_up" else "提醒"
        rid = int(payload.get("id") or 0)
        if getattr(self, "chat", None) is not None:
            self.chat.add_notice(f"⏰ {prefix}：{content}", reminder_id=rid)
        reminder_sound.play(self.settings.value("reminder_sound", "", type=str) or "")
        self._toast(f"⏰ {prefix}：{content}", "info", 8000)
        QApplication.alert(self, 0)
        self._refresh_all()
        if voice.speaker.enabled:
            voice.speaker.speak(f"提醒：{content}")

    def _edit_reminder_by_id(self, reminder_id: int):
        self.tabs.setCurrentWidget(self.reminder_page)
        if self.reminder_page.select_reminder(reminder_id):
            self.reminder_page.edit_reminder()

    def closeEvent(self, event):
        if self._asr_worker and self._asr_worker.isRunning():
            self._asr_worker.stop()
            self._asr_worker.wait(2000)
        if self._worker and self._worker.isRunning():
            self._worker.wait(2000)
        try:
            self.routine_runner.stop()
        except Exception:
            pass
        voice.speaker.shutdown()
        self.sched.shutdown()
        super().closeEvent(event)


def health_check() -> bool:
    return True
