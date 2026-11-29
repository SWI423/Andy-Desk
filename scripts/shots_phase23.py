"""
生成 Phase 2/3 的三张验收截图（独立临时库，不碰真实数据）
用法：python scripts/shots_phase23.py
输出：docs/images/capability_panel.png / routine_preview.png / setup_wizard.png
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["ANDY_HOME"] = tempfile.mkdtemp(prefix="andy_shots_")
os.environ["ANDY_APPROVAL_MODE"] = "auto"
os.environ["TTS_ENABLED"] = "0"
os.environ["ASR_ENABLED"] = "0"

import config  # noqa: E402

config.ensure_dirs()
from core import capabilities, db, routine  # noqa: E402

db.init_db()
capabilities.ensure_layout(seed=True)
from core.profile import ensure_first_user  # noqa: E402

ensure_first_user()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from desktop.main_window import BaymaxWindow, RoutineDialog  # noqa: E402
from desktop.theme import STYLE  # noqa: E402
from desktop.wizard import SetupWizard  # noqa: E402

OUT = os.path.join(ROOT, "docs", "images")
os.makedirs(OUT, exist_ok=True)


def save(widget, name):
    widget.grab().save(os.path.join(OUT, name))
    print("saved", name)


app = QApplication(sys.argv)
app.setStyleSheet(STYLE)

window = BaymaxWindow()
window.resize(1320, 860)
window.show()
app.processEvents()

for i in range(window.tabs.count()):
    if window.tabs.tabText(i) == "能力":
        window.tabs.setCurrentIndex(i)
        break
app.processEvents()
save(window, "capability_panel.png")

preview = routine.build(capabilities.recipe("morning_brief"))
dlg = RoutineDialog(preview)
dlg.show()
app.processEvents()
save(dlg, "routine_preview.png")
dlg.close()

wizard = SetupWizard()
wizard.api_key.clear()          # 截图里不留真实 Key 长度
wizard.api_key.setPlaceholderText("粘贴你的 API Key（只存本机 .env）")
wizard.show()
app.processEvents()
save(wizard, "setup_wizard.png")
wizard.close()

window.close()
app.processEvents()
print("done")
