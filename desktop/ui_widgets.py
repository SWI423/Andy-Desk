"""桌面层 ui_widgets.py —— UI/UX 精修用的自绘小件

只放视觉组件，不放业务：
- make_icon：用 QPainter 画 24×24 线性图标，避免额外图片资源与打包缺失
- IconButton：26×26 图标按钮（语音/语种/朗读/停止）
- ActivityLine：工具进行中的「三点呼吸 + 3px 细进度条」单行
- EmptyState：空表格的图标 + 一句引导 + 主按钮
- PermissionDialog：中文「允许这次 / 不允许」权限确认框，替换 QMessageBox
- apply_table_style / apply_tooltips：表格行高、斑马纹、完整文本浮层
"""

from datetime import datetime
import html
import math
import re

from PyQt6.QtCore import QLineF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QTableWidget, QVBoxLayout, QWidget,
)

INK = "#244137"
MUTED = "#71877c"
MUTED_2 = "#8a9c92"
GREEN = "#2f7d62"
GREEN_SOFT = "#62b394"


# ---------------- 图标 ----------------

def _paint_glyph(p: QPainter, kind: str):
    """在 24×24 坐标系里画一个线性图标；调用方负责缩放与画笔。"""
    if kind == "book":
        path = QPainterPath()
        path.moveTo(4, 5.5)
        path.cubicTo(7, 4, 10, 4, 12, 5.5)
        path.cubicTo(14, 4, 17, 4, 20, 5.5)
        path.lineTo(20, 19.5)
        path.cubicTo(17, 18, 14, 18, 12, 19.5)
        path.cubicTo(10, 18, 7, 18, 4, 19.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(12, 6, 12, 19)
    elif kind == "work":
        p.drawRoundedRect(3, 7, 18, 13, 2, 2)
        path = QPainterPath()
        path.moveTo(9, 7)
        path.lineTo(9, 5)
        path.cubicTo(9, 3.9, 9.9, 3, 11, 3)
        path.lineTo(13, 3)
        path.cubicTo(14.1, 3, 15, 3.9, 15, 5)
        path.lineTo(15, 7)
        p.drawPath(path)
        p.drawLine(3, 12, 21, 12)
    elif kind == "life":
        path = QPainterPath()
        path.moveTo(12, 20)
        path.cubicTo(4, 14.2, 3, 9.2, 6, 6.6)
        path.cubicTo(8.6, 4.4, 11, 5.8, 12, 7.6)
        path.cubicTo(13, 5.8, 15.4, 4.4, 18, 6.6)
        path.cubicTo(21, 9.2, 20, 14.2, 12, 20)
        p.drawPath(path)
    elif kind == "bell":
        path = QPainterPath()
        path.moveTo(18, 8)
        path.cubicTo(18, 4.7, 15.3, 2, 12, 2)
        path.cubicTo(8.7, 2, 6, 4.7, 6, 8)
        path.cubicTo(6, 15, 3, 16, 3, 16)
        path.lineTo(21, 16)
        path.cubicTo(21, 16, 18, 15, 18, 8)
        p.drawPath(path)
        p.drawLine(10, 21, 14, 21)
    elif kind == "memory":
        p.drawRect(5, 4, 14, 16)
        p.drawLine(9, 8, 15, 8)
        p.drawLine(9, 12, 15, 12)
        p.drawLine(9, 16, 12, 16)
    elif kind == "knowledge":
        path = QPainterPath()
        path.moveTo(4, 5)
        path.lineTo(10, 5)
        path.cubicTo(11.7, 5, 13, 6.3, 13, 8)
        path.lineTo(13, 19)
        path.cubicTo(13, 17.3, 11.7, 16, 10, 16)
        path.lineTo(4, 16)
        path.closeSubpath()
        p.drawPath(path)
        path2 = QPainterPath()
        path2.moveTo(20, 5)
        path2.lineTo(14, 5)
        path2.cubicTo(12.3, 5, 11, 6.3, 11, 8)
        path2.lineTo(11, 19)
        path2.cubicTo(11, 17.3, 12.3, 16, 14, 16)
        path2.lineTo(20, 16)
        path2.closeSubpath()
        p.drawPath(path2)
    elif kind == "star":
        pts = []
        for i in range(10):
            r = 9 if i % 2 == 0 else 3.9
            ang = -math.pi / 2 + i * math.pi / 5
            pts.append((12 + r * math.cos(ang), 12 + r * math.sin(ang)))
        path = QPainterPath()
        path.moveTo(*pts[0])
        for x, y in pts[1:]:
            path.lineTo(x, y)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "mic":
        p.drawRoundedRect(9, 3, 6, 11, 3, 3)
        path = QPainterPath()
        path.moveTo(5, 11)
        path.cubicTo(5, 14.9, 8.1, 18, 12, 18)
        path.cubicTo(15.9, 18, 19, 14.9, 19, 11)
        p.drawPath(path)
        p.drawLine(12, 18, 12, 21)
        p.drawLine(QLineF(8.5, 21, 15.5, 21))
    elif kind == "globe":
        p.drawEllipse(3, 3, 18, 18)
        p.drawLine(3, 12, 21, 12)
        path = QPainterPath()
        path.moveTo(12, 3)
        path.cubicTo(15.2, 6, 15.2, 18, 12, 21)
        p.drawPath(path)
        path = QPainterPath()
        path.moveTo(12, 3)
        path.cubicTo(8.8, 6, 8.8, 18, 12, 21)
        p.drawPath(path)
    elif kind == "speaker":
        path = QPainterPath()
        path.moveTo(4, 9)
        path.lineTo(8, 9)
        path.lineTo(13, 5)
        path.lineTo(13, 19)
        path.lineTo(8, 15)
        path.lineTo(4, 15)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(13, 8, 7, 8, -70 * 16, 140 * 16)
    elif kind == "stop":
        p.drawEllipse(3, 3, 18, 18)
        p.save()
        p.setBrush(p.pen().color())
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(8, 8, 8, 8, 1, 1)
        p.restore()
    elif kind == "plus":
        p.drawLine(12, 4, 12, 20)
        p.drawLine(4, 12, 20, 12)
    elif kind == "calendar":
        p.drawRoundedRect(3, 5, 18, 16, 2, 2)
        p.drawLine(3, 10, 21, 10)
        p.drawLine(8, 3, 8, 7)
        p.drawLine(16, 3, 16, 7)
    elif kind == "folder":
        path = QPainterPath()
        path.moveTo(3, 6)
        path.lineTo(9, 6)
        path.lineTo(11, 8)
        path.lineTo(21, 8)
        path.lineTo(21, 19)
        path.lineTo(3, 19)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "refresh":
        path = QPainterPath()
        path.arcMoveTo(1, 1, 22, 22, 40)
        path.arcTo(1, 1, 22, 22, 40, 280)
        p.drawPath(path)
        p.drawLine(QLineF(17.5, 3, 21.5, 3))
        p.drawLine(QLineF(21.5, 3, 21.5, 7))
    elif kind == "play":
        path = QPainterPath()
        path.moveTo(8, 5)
        path.lineTo(19, 12)
        path.lineTo(8, 19)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "clock":
        p.drawEllipse(3, 3, 18, 18)
        p.drawLine(12, 7, 12, 12)
        p.drawLine(12, 12, 16, 14)
    elif kind == "shield":
        path = QPainterPath()
        path.moveTo(12, 3)
        path.lineTo(20, 7)
        path.lineTo(20, 12)
        path.cubicTo(20, 17, 16.6, 20, 12, 21)
        path.cubicTo(7.4, 20, 4, 17, 4, 12)
        path.lineTo(4, 7)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QLineF(9, 12, 11.4, 14.4))
        p.drawLine(QLineF(11.4, 14.4, 15.6, 10.2))
    elif kind == "gear":
        p.drawEllipse(9, 9, 6, 6)
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(QLineF(12 + 6.2 * math.cos(a), 12 + 6.2 * math.sin(a),
                              12 + 8.6 * math.cos(a), 12 + 8.6 * math.sin(a)))
    elif kind == "inbox":
        p.drawRoundedRect(4, 4, 16, 16, 2, 2)
        p.drawLine(9, 9, 15, 9)
        p.drawLine(9, 13, 15, 13)


def icon_pixmap(kind: str, color: str = GREEN, size: int = 16) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size / 24.0, size / 24.0)
    pen = QPen(QColor(color))
    pen.setWidthF(1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    _paint_glyph(p, kind)
    p.end()
    return pm


def make_icon(kind: str, color: str = GREEN, size: int = 16) -> QIcon:
    return QIcon(icon_pixmap(kind, color, size))


class ClickableFrame(QFrame):
    """可点击的卡片：鼠标手型 + 左键释放信号（统计卡用）。"""

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def mouseReleaseEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class IconButton(QPushButton):
    """26×26 的线性图标按钮；保留 setToolTip，去掉文字占位。"""

    def __init__(self, kind: str, tooltip: str, parent=None,
                 checkable: bool = False, color: str = "#4d675a"):
        super().__init__(parent)
        self._kind = kind
        self._color = color
        self.setObjectName("toolIcon")
        self.setCheckable(checkable)
        self.setFixedSize(26, 26)
        self.setIconSize(QSize(16, 16))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._apply(color)
        self.setToolTip(tooltip)

    def _apply(self, color: str):
        self.setIcon(make_icon(self._kind, color, 16))

    def set_icon_color(self, color: str):
        self._color = color
        self._apply(color)


class ElideLabel(QWidget):
    """单行说明文字：按可用宽度省略，完整文本进 ToolTip。"""

    def __init__(self, text: str, color: str = INK, size: float = 8.6,
                 parent=None):
        super().__init__(parent)
        self._text = text
        self._color = color
        self._size = size
        self.setToolTip(text)
        self.setFixedHeight(16)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont(self.font())
        font.setPointSizeF(self._size)
        p.setFont(font)
        p.setPen(QColor(self._color))
        fm = p.fontMetrics()
        text = fm.elidedText(self._text, Qt.TextElideMode.ElideRight,
                             max(10, self.width() - 2))
        p.drawText(0, (self.height() + fm.ascent() - fm.descent()) // 2, text)
        p.end()


# ---------------- 工具进行中 ----------------

class ActivityLine(QWidget):
    """一行「文字 + 三个呼吸点 + 3px 细进度条」，不新增卡片。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._phase = 0
        self._timer = QTimer(self)
        self._timer.setInterval(220)
        self._timer.timeout.connect(self._tick)
        self.setFixedHeight(22)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.hide()

    def _tick(self):
        self._phase = (self._phase + 1) % 6
        self.update()

    def set_text(self, text: str):
        self._text = text or ""
        if not self._text:
            self._timer.stop()
            self.hide()
            return
        if not self.isVisible():
            self.show()
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def paintEvent(self, event):
        if not self._text:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont(self.font())
        font.setPointSizeF(8.6)
        p.setFont(font)
        p.setPen(QColor(GREEN))
        fm = p.fontMetrics()
        text = fm.elidedText(self._text, Qt.TextElideMode.ElideRight,
                             max(40, self.width() - 110))
        p.drawText(2, (self.height() + fm.ascent() - fm.descent()) // 2, text)
        x = 2 + fm.horizontalAdvance(text) + 8
        base = self.height() // 2
        for i in range(3):
            alpha = 255 if (self._phase // 2) == i else 90
            c = QColor(GREEN_SOFT)
            c.setAlpha(alpha)
            p.setBrush(c)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(x + i * 7, base - 2, 4, 4)
        # 右侧细进度条
        bar_w, bar_h = 62, 3
        bx = self.width() - bar_w - 4
        by = base - bar_h // 2
        p.setBrush(QColor("#e9f1eb"))
        p.drawRoundedRect(bx, by, bar_w, bar_h, 1.5, 1.5)
        ratio = 0.35 + 0.12 * (self._phase % 5)
        p.setBrush(QColor("#3d9374"))
        p.drawRoundedRect(bx, by, int(bar_w * ratio), bar_h, 1.5, 1.5)
        p.end()


# ---------------- 空状态 ----------------

class EmptyState(QWidget):
    """表格为空时的引导：图标 + 灰字 + 主按钮。"""

    def __init__(self, message: str, button_text: str = "", on_click=None,
                 icon: str = "inbox", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 22, 20, 22)
        lay.setSpacing(10)
        lay.addStretch(1)
        art = QLabel()
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        art.setPixmap(icon_pixmap(icon, "#a9c4b5", 44))
        lay.addWidget(art, 0, Qt.AlignmentFlag.AlignHCenter)
        text = QLabel(message)
        text.setObjectName("muted")
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(text)
        if button_text and on_click:
            btn = QPushButton(button_text)
            btn.setObjectName("primary")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(on_click)
            lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)


# ---------------- 权限确认 ----------------

LEVEL_RISK = {
    "write_local": ("写入 · 需确认", "permRiskWrite"),
    "write": ("写入 · 需确认", "permRiskWrite"),
    "execute": ("执行 · 高危", "permRiskExec"),
    "exec": ("执行 · 高危", "permRiskExec"),
    "network": ("联网 · 需确认", "permRiskNet"),
    "net": ("联网 · 需确认", "permRiskNet"),
    "account": ("账号 · 高危", "permRiskExec"),
}


class PermissionDialog(QDialog):
    """替换系统 QMessageBox：中文按钮、默认拒绝、脱敏参数、级别风险标签。"""

    def __init__(self, tool: str, level: str, level_label: str,
                 args_text: str, subtitle: str = "本次操作需要你的明确许可",
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle("权限确认")
        self.setModal(True)
        self.setMinimumWidth(440)
        self._result = False

        risk_text, risk_obj = LEVEL_RISK.get(level, ("需确认", "permRiskWrite"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(0)

        head = QFrame()
        head.setObjectName("permHead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 12)
        hl.setSpacing(11)
        ico = QLabel()
        ico.setObjectName("permIcon")
        ico.setFixedSize(38, 38)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setPixmap(icon_pixmap("shield", "#bf7b2e", 20))
        hl.addWidget(ico)
        txt = QVBoxLayout()
        txt.setSpacing(2)
        title = QLabel("Andy 请求执行操作")
        title.setObjectName("permTitle")
        sub = QLabel(subtitle)
        sub.setObjectName("permSub")
        txt.addWidget(title)
        txt.addWidget(sub)
        hl.addLayout(txt)
        hl.addStretch(1)
        need = QLabel("需确认")
        need.setObjectName("permBadge")
        hl.addWidget(need, 0, Qt.AlignmentFlag.AlignTop)
        outer.addWidget(head)

        def add_row(key: str, value: str, obj: str = "permVal"):
            row = QFrame()
            row.setObjectName("permRow")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 7, 0, 7)
            rl.setSpacing(10)
            k = QLabel(key)
            k.setObjectName("permKey")
            k.setFixedWidth(60)
            v = QLabel(value)
            v.setObjectName(obj)
            v.setWordWrap(True)
            if obj.startswith("permRisk"):
                v.setSizePolicy(QSizePolicy.Policy.Maximum,
                                QSizePolicy.Policy.Preferred)
                v.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            rl.addWidget(k, 0, Qt.AlignmentFlag.AlignTop)
            rl.addWidget(v, 1)
            outer.addWidget(row)

        add_row("工具", tool, "permCode")
        add_row("权限级别", risk_text, risk_obj)
        add_row("参数", args_text or "（无）", "permCode")
        outer.addSpacing(6)

        note = QLabel("默认焦点在「不允许」· 敏感参数显示为 ****")
        note.setObjectName("permNote")
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(note)

        acts = QHBoxLayout()
        acts.setContentsMargins(0, 12, 0, 0)
        acts.addStretch(1)
        no = QPushButton("不允许")
        no.setObjectName("permDeny")
        no.setMinimumWidth(96)
        no.clicked.connect(self.reject)
        yes = QPushButton("允许这次")
        yes.setObjectName("primary")
        yes.setMinimumWidth(96)
        yes.clicked.connect(self.accept)
        acts.addWidget(no)
        acts.addWidget(yes)
        outer.addLayout(acts)

        # 默认焦点与回车都落在「不允许」
        no.setDefault(True)
        no.setFocus()

    @staticmethod
    def ask(parent, tool: str, level: str, level_label: str,
            args_text: str, subtitle: str = "本次操作需要你的明确许可") -> bool:
        dlg = PermissionDialog(tool, level, level_label, args_text,
                               subtitle=subtitle, parent=parent)
        return dlg.exec() == QDialog.DialogCode.Accepted


# ---------------- 表格 ----------------

def apply_table_style(table: QTableWidget):
    """行高 38、斑马纹、两行换行、整行选中；视觉与 theme.py 的分隔线配合。"""
    table.setWordWrap(True)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setDefaultSectionSize(38)
    table.setTextElideMode(Qt.TextElideMode.ElideRight)
    table.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


def apply_tooltips(table: QTableWidget):
    """把每个非空单元格的完整文本挂成悬浮提示（截断时能看到全文）。"""
    for r in range(table.rowCount()):
        for c in range(table.columnCount()):
            item = table.item(r, c)
            if item is None:
                continue
            text = item.text().strip()
            if text and text not in ("—", "-") and not item.toolTip():
                item.setToolTip(text)


def perm_chip(text: str) -> QLabel:
    """能力页「权限」列的四色标签。"""
    label = QLabel(text)
    mapping = {"读取": "permRead", "只读": "permRead", "写入": "permWrite",
               "执行": "permExec", "网络": "permNet"}
    label.setObjectName(mapping.get(text, "permRead"))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setFixedHeight(20)
    return label


def now_hm() -> str:
    return datetime.now().strftime("%H:%M")


# ---------------- 轻量 Markdown → 富文本 ----------------

def _md_inline(text: str) -> str:
    text = html.escape(text)
    text = re.sub(r"`([^`]+)`",
                  r'<span style="font-family:Consolas,monospace; background:#f0f7f3;'
                  r' color:#245a45; padding:1px 4px;">\1</span>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", text)
    return text


def render_markdown_html(text: str) -> str:
    """把模型常见输出（段落 / 列表 / 代码块 / 标题 / 粗体）排成易读 HTML。

    只做展示层转换，不追求完整 Markdown；未知语法原样保留。
    """
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    para = []
    code = []
    in_code = False
    list_kind = ""
    list_items = []

    def flush_para():
        nonlocal para
        if para:
            out.append('<p style="margin:0 0 8px 0;">' + "<br>".join(
                _md_inline(x) for x in para) + "</p>")
            para = []

    def flush_list():
        nonlocal list_items, list_kind
        if list_items:
            tag = "ol" if list_kind == "ol" else "ul"
            out.append(f'<{tag} style="margin:0 0 8px 0; padding-left:18px;">')
            out.extend(f"<li>{_md_inline(x)}</li>" for x in list_items)
            out.append(f"</{tag}>")
        list_items = []
        list_kind = ""

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            flush_para()
            flush_list()
            if in_code:
                out.append(
                    '<pre style="font-family:Consolas,monospace; font-size:12px;'
                    ' background:#f3f8f5; color:#244137; padding:8px 10px;'
                    ' margin:0 0 8px 0; white-space:pre-wrap;">'
                    + html.escape("\n".join(code)) + "</pre>")
                code = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code.append(line)
            continue
        if not stripped:
            flush_para()
            flush_list()
            continue
        m = re.match(r"^(#{1,3})\s+(.+)$", stripped)
        if m:
            flush_para()
            flush_list()
            size = {1: 15, 2: 14, 3: 13}.get(len(m.group(1)), 13)
            out.append(
                f'<div style="font-size:{size}px; font-weight:700; color:#173b2e;'
                f' margin:2px 0 6px 0;">{_md_inline(m.group(2))}</div>')
            continue
        m = re.match(r"^\s*[-*+]\s+(.+)$", line)
        if m:
            flush_para()
            if list_kind not in ("", "ul"):
                flush_list()
            list_kind = "ul"
            list_items.append(m.group(1))
            continue
        m = re.match(r"^\s*\d+[.)]\s+(.+)$", line)
        if m:
            flush_para()
            if list_kind not in ("", "ol"):
                flush_list()
            list_kind = "ol"
            list_items.append(m.group(1))
            continue
        flush_list()
        para.append(line)

    flush_para()
    flush_list()
    if in_code:  # 流未闭合的代码块也要显示出来
        out.append(
            '<pre style="font-family:Consolas,monospace; font-size:12px;'
            ' background:#f3f8f5; color:#244137; padding:8px 10px;'
            ' white-space:pre-wrap;">' + html.escape("\n".join(code)) + "</pre>")
    return "".join(out) or _md_inline(text or "")

