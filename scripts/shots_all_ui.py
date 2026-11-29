"""导出全部 UI 界面截图（独立临时库，不碰正式 data/baymax.db）

用法：
    python scripts/shots_all_ui.py                 # 默认输出到 桌面\\Andy_UI截图
    python scripts/shots_all_ui.py D:\\some\\dir

覆盖：7 个页签（学习/工作/生活/提醒/记忆/知识/能力）+ 6 个弹窗
     （新建任务、新建提醒、语种音色、例程预览、首次向导、编辑记忆）+ 权限确认框
说明：演示数据只写临时 ANDY_HOME，关掉窗口即丢弃。
"""
from __future__ import annotations

import datetime as dt
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.expanduser("~"), "Desktop", "Andy_UI截图")

os.environ["ANDY_HOME"] = tempfile.mkdtemp(prefix="andy_ui_")
os.environ["ANDY_APPROVAL_MODE"] = "auto"      # 截图过程不弹确认
os.environ["TTS_ENABLED"] = "0"
os.environ["ASR_ENABLED"] = "0"
os.environ["ROUTINE_ENABLED"] = "0"            # 别让后台例程抢焦点

import config  # noqa: E402

config.ensure_dirs()
from core import capabilities, db, memory, rag, routine, scheduler, tasks  # noqa: E402
from core.profile import ensure_first_user  # noqa: E402

db.init_db()
capabilities.ensure_layout(seed=True)
ensure_first_user()

os.makedirs(OUT, exist_ok=True)


def seed_data() -> None:
    now = dt.datetime.now()

    def at(days: int, hour: int, minute: int = 0) -> str:
        d = (now + dt.timedelta(days=days)).replace(
            hour=hour, minute=minute, second=0, microsecond=0)
        return d.strftime("%Y-%m-%d %H:%M")

    t1 = tasks.create_task("模电实验报告", "study", 1, at(1, 18), notes="含仿真截图与误差分析")
    if t1.get("id"):
        tasks.update_task(t1["id"], status="doing", progress=40)
    tasks.create_task("软考真题：图与排序", "study", 2, at(3, 21))
    t3 = tasks.create_task("春招投递 5 家 Java 后端", "work", 1, at(2, 12))
    if t3.get("id"):
        tasks.update_task(t3["id"], progress=20)
    tasks.create_task("按 AI 应用方向改一版简历", "work", 2)
    tasks.create_task("交电费", "life", 1, at(0, 20))
    tasks.create_task("交周报", "work", 2, at(1, 20))

    scheduler.create_reminder("把电费交了", "once", at(0, 20))
    scheduler.create_reminder("收拾书包，别忘充电线", "daily", "22:30")

    memory.upsert_fact("name", "Wen", "general", 0.99, block="persona")
    memory.upsert_fact("目标", "Java 后端 / AI 应用实习", "work", 0.9, block="human")
    memory.upsert_fact("偏好", "晚上 11 点后不打扰", "life", 0.9, block="human")
    memory.upsert_fact("项目", "Baymax 健康陪伴机器人", "work", 0.9, block="projects")
    memory.upsert_fact("考试", "软考软件设计师 2026-11-08", "study", 0.9, block="episodic")
    memory.upsert_fact("协作方式", "先给结论再给细节", "general", 0.8, block="procedural")

    note = os.path.join(os.environ["ANDY_HOME"], "软考_数据结构要点.md")
    with open(note, "w", encoding="utf-8") as fh:
        fh.write("# 软考·数据结构要点\n\n"
                 "## 关键路径\nAOE 网中从源点到汇点路径长度最长的路径，决定工程最短工期。\n\n"
                 "## 平衡二叉树\n任意结点左右子树高度差不超过 1；插入后失衡需 LL/RR/LR/RL 旋转。\n\n"
                 "## 排序稳定性\n稳定：冒泡、插入、归并、基数；不稳定：快排、希尔、堆排、选择。\n")
    rag.import_file(note, space="软考", title="软考·数据结构要点")


seed_data()

# 让「能力页 → 最近工具审计」不是空表：跑两条真实的只读工具，
# 再按实际发生的调用补审计（tools.call_tool 本身不写 audit，写审计的是 brain.run_calls）
from core import audit as audit_log, tools as tool_registry  # noqa: E402

for tool_name, tool_args in (("task_list", {"status": "todo"}), ("overview_today", {})):
    started = dt.datetime.now()
    ok = True
    try:
        tool_registry.call_tool(tool_name, tool_args)
    except Exception as exc:  # 截图不该因工具报错整体失败
        ok = False
        print(f"[WARN] {tool_name}: {exc}")
    cost = int((dt.datetime.now() - started).total_seconds() * 1000)
    audit_log.record(tool_name, "read", tool_args, decision="auto",
                     executed=True, ok=ok, duration_ms=cost, source="shots")

from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from desktop.main_window import (  # noqa: E402
    BaymaxWindow, MemoryDialog, ReminderDialog, RoutineDialog, TaskDialog,
    TaskOverviewDialog, VoiceDialog,
)
from desktop.theme import STYLE  # noqa: E402
from desktop.wizard import SetupWizard  # noqa: E402

app = QApplication(sys.argv)
app.setStyleSheet(STYLE)

made: list[tuple[str, str]] = []


def shot(widget, filename: str, what: str) -> None:
    path = os.path.join(OUT, filename)
    widget.grab().save(path)
    made.append((filename, what))
    print("saved", filename)


window = BaymaxWindow()
window.resize(1400, 900)
window.show()
app.processEvents()

# 对话区放两轮示例，让首屏不是空白
window.chat.add_user("明天要交周报，帮我记一下")
window.chat.add_assistant("记好了：明天 20:00 交周报，已放进「工作」。")
window.chat.finish_assistant()
window.chat.add_meta("需要确认：reminder_create · 写入本地数据")
window.chat.add_assistant(
    "**明天安排**\n\n1. 上午改简历，重点补 AI 应用经历\n"
    "2. 下午 16:00 前交周报\n\n`task_create` 已写入本地，共 2 项。")
window.chat.finish_assistant()
app.processEvents()

tab_files = {
    "学习": ("01_学习页.png", "学习领域任务列表与进度"),
    "工作": ("02_工作页.png", "工作领域任务列表，含春招投递与简历"),
    "生活": ("03_生活页.png", "生活领域任务与今日到期"),
    "提醒": ("04_提醒页.png", "一次性与每日提醒"),
    "记忆": ("05_记忆页.png", "五类记忆块、来源与置信度"),
    "知识": ("06_知识页.png", "课程空间与导入文档"),
    "能力": ("07_能力页.png", "四类能力与最近审计"),
}
for i in range(window.tabs.count()):
    text = window.tabs.tabText(i)
    window.tabs.setCurrentIndex(i)
    page = window.tabs.widget(i)
    if hasattr(page, "refresh"):
        page.refresh()
    app.processEvents()
    filename, what = tab_files.get(text, (f"tab_{i}.png", text))
    shot(window, filename, what)

dlg = TaskDialog(default_domain="study")
dlg.title_edit.setText("整理答辩 PPT 提纲")
dlg.notes_edit.setPlainText("先列 5 页骨架，再补图")
dlg.due_check.setChecked(True)
dlg.show()
app.processEvents()
shot(dlg, "08_新建任务弹窗.png", "新建任务：日期与时间分开，可键盘改，也可点日历")
dlg.close()

rows = [t for t in tasks.list_tasks(include_done=False, limit=200)
        if t.get("due_at") and t["due_at"][:10] <= dt.date.today().isoformat()]
ov = TaskOverviewDialog(f"今日到期 / 逾期 · {len(rows)} 项", rows, window)
ov.show()
app.processEvents()
shot(ov, "15_统计卡清单.png", "点统计卡弹出的任务清单，双击打开对应任务")
ov.close()

first_reminder = scheduler.list_reminders()[0]
rdlg = ReminderDialog(first_reminder)
rdlg.show()
app.processEvents()
shot(rdlg, "16_编辑提醒弹窗.png", "点提醒气泡或双击列表行，改内容/日期/时间")
rdlg.close()

dlg = ReminderDialog()
dlg.content_edit.setText("给导师发进度邮件")
dlg.show()
app.processEvents()
shot(dlg, "09_新建提醒弹窗.png", "新建提醒：一次性/每天/每周")
dlg.close()

dlg = VoiceDialog("zh-CN", "follow")
dlg.show()
app.processEvents()
shot(dlg, "10_语种与音色弹窗.png", "回复语种与朗读音色分别设置")
dlg.close()

preview = routine.build(capabilities.recipe("morning_brief"))
dlg = RoutineDialog(preview)
dlg.show()
app.processEvents()
shot(dlg, "11_例程预览弹窗.png", "早间简报先预览，收下才进对话")
dlg.close()

wizard = SetupWizard()
wizard.api_key.clear()          # 截图不留任何 Key 长度
wizard.api_key.setPlaceholderText("粘贴你的 API Key（只存本机 .env）")
wizard.show()
app.processEvents()
shot(wizard, "12_首次设置向导.png", "三步向导：模型 / 数据目录 / 麦克风扬声器")
wizard.close()

fact = {"id": 1, "predicate": "目标", "obj": "Java 后端 / AI 应用实习",
        "block": "human", "confidence": 0.9}
dlg = MemoryDialog(fact)
dlg.show()
app.processEvents()
shot(dlg, "13_编辑记忆弹窗.png", "手动纠正记忆：内容/类别/置信度")
dlg.close()

from desktop.ui_widgets import PermissionDialog
box = PermissionDialog(
    "task_create", "write_local", "写入 · 需确认",
    '{"title": "交电费", "domain": "life", "due_at": "2026-11-29 20:00", '
    '"api_key": "****"}',
    subtitle="本次操作会写入你的数据，需要你点头")
box.show()
app.processEvents()
shot(box, "14_权限确认弹窗.png", "写/执行/联网前的确认，参数已脱敏，默认拒绝")
box.close()

# 真实对话全流程截图（由 smoke_gui.py 跑出来的，不是摆拍）
gui_flow = os.path.join(ROOT, "logs", "gui_flow.png")
if os.path.exists(gui_flow):
    shutil.copyfile(gui_flow, os.path.join(OUT, "00_对话全流程_实测.png"))
    made.insert(0, ("00_对话全流程_实测.png", "真实模型跑通建任务→对话→提醒浮层（smoke_gui.py）"))

lines = ["Andy 界面截图（自动生成，演示数据来自临时库，不含真实聊天与密钥）", ""]
lines += [f"{name}    {what}" for name, what in made]
lines += [
    "",
    "试用建议顺序：",
    "1. 学习/工作/生活：看三线看板计数与任务进度条是否随任务变化；",
    "2. 新建任务 → 填标题与截止 → 保存，看是否立刻出现在对应页；",
    "3. 提醒页新建一条“1 分钟后”的提醒，等它弹浮层；",
    "4. 对话里问“我明天有什么事”“我设了哪些提醒”，验证工具调用与权限确认；",
    "5. 记忆页改一条记忆的类别/置信度，再回对话问相关事实；",
    "6. 知识页导入一份 PDF/DOCX，问“关键路径是什么”，看是否带 [文档#片段] 引用；",
    "7. 能力页启用/禁用配方，点“读技能”看目录，下方审计表能看到刚才的工具调用；",
    "8. 右上角“语言/音色”分别切语种和音色，确认互不覆盖。",
]
with open(os.path.join(OUT, "说明.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines))

window.close()
app.processEvents()
print("done ->", OUT)
