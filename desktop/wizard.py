"""
首次启动向导 wizard.py（P3-5）
填 API Key / 选模型、看清数据目录、检测麦克风与扬声器，保存到 USER_DATA_DIR/.env。
目标是“不看 README 也能跑起来”，所以每一步都给一句人话解释。
"""

import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QComboBox,
    QLineEdit, QPushButton, QDialogButtonBox, QTextEdit, QMessageBox, QGroupBox,
)

from config import (LLM_PROVIDERS, USER_DATA_DIR, USER_ENV_PATH, ensure_dirs,
                    paths_report)


def _read_env(path: str) -> dict:
    data = {}
    if not os.path.isfile(path):
        return data
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip()
    return data


def save_env(values: dict, path: str = None) -> str:
    """合并写入 .env：保留已有键，只覆盖本次填的"""
    target = path or USER_ENV_PATH
    os.makedirs(os.path.dirname(target), exist_ok=True)
    data = _read_env(target)
    data.update({k: str(v) for k, v in values.items() if v is not None and str(v) != ""})
    lines = ["# Andy 用户配置（向导生成，升级 exe 不会覆盖）"]
    lines += [f"{k}={v}" for k, v in sorted(data.items())]
    with open(target, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return target


def needs_setup() -> bool:
    from core import llm
    from core.profile import get_user_name
    return (not llm.configured()) or (not get_user_name())


class SetupWizard(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Andy 首次设置")
        self.resize(560, 560)
        self.setModal(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 14)
        lay.setSpacing(10)

        intro = QLabel(
            "三步就能用：① 选模型并填 Key ② 看清数据放哪 ③ 试一下麦克风和扬声器。\n"
            "所有设置只存本机，不会上传。")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        # 1. 模型
        box = QGroupBox("1. 模型")
        form = QFormLayout(box)
        self.provider = QComboBox()
        for name, cfg in LLM_PROVIDERS.items():
            self.provider.addItem(f"{name}（{cfg['model']}）", name)
        self.provider.currentIndexChanged.connect(self._fill_provider)
        form.addRow("服务商", self.provider)
        self.base_url = QLineEdit()
        form.addRow("接口地址", self.base_url)
        self.model = QLineEdit()
        form.addRow("模型名", self.model)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("本地模型可留空")
        form.addRow("API Key", self.api_key)
        test_row = QHBoxLayout()
        self.test_btn = QPushButton("测试连接")
        self.test_btn.setObjectName("ghost")
        self.test_btn.clicked.connect(self._test)
        test_row.addWidget(self.test_btn)
        self.test_result = QLabel("")
        self.test_result.setObjectName("muted")
        test_row.addWidget(self.test_result, 1)
        form.addRow("", test_row)
        lay.addWidget(box)

        # 2. 数据目录
        box2 = QGroupBox("2. 数据放在哪")
        v2 = QVBoxLayout(box2)
        info = paths_report()
        self.path_label = QLabel(
            f"程序目录：{info['app_dir']}\n用户数据：{USER_DATA_DIR}\n"
            f"数据库：{info['db_path']}\n\n升级程序不会覆盖这里的数据库、日志和配置。")
        self.path_label.setWordWrap(True)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v2.addWidget(self.path_label)
        open_btn = QPushButton("打开数据目录")
        open_btn.setObjectName("ghost")
        open_btn.clicked.connect(self._open_dir)
        v2.addWidget(open_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(box2)

        # 3. 设备
        box3 = QGroupBox("3. 麦克风与扬声器")
        v3 = QVBoxLayout(box3)
        row = QHBoxLayout()
        mic_btn = QPushButton("检测麦克风")
        mic_btn.setObjectName("ghost")
        mic_btn.clicked.connect(self._check_mic)
        spk_btn = QPushButton("试听语音")
        spk_btn.setObjectName("ghost")
        spk_btn.clicked.connect(self._test_speaker)
        row.addWidget(mic_btn)
        row.addWidget(spk_btn)
        row.addStretch(1)
        v3.addLayout(row)
        self.device_label = QLabel("还没检测")
        self.device_label.setObjectName("muted")
        self.device_label.setWordWrap(True)
        v3.addWidget(self.device_label)
        lay.addWidget(box3)

        lay.addStretch(1)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存并启动")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("稍后设置")
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)

        # 默认值：优先当前 provider
        from core import llm
        names = [self.provider.itemData(i) for i in range(self.provider.count())]
        idx = names.index(llm.current_name()) if llm.current_name() in names else 0
        self.provider.setCurrentIndex(idx)
        self._fill_provider()

    def _fill_provider(self):
        name = self.provider.currentData()
        cfg = LLM_PROVIDERS.get(name, {})
        self.base_url.setText(cfg.get("base_url", ""))
        self.model.setText(cfg.get("model", ""))
        self.api_key.setText(cfg.get("api_key", ""))
        local = name in ("ollama", "lmstudio")
        self.api_key.setEnabled(not local)
        self.api_key.setPlaceholderText("本地模型不需要 Key" if local else "粘贴你的 API Key")

    def _test(self):
        from openai import OpenAI
        name = self.provider.currentData()
        key = self.api_key.text().strip() or ("local" if name in ("ollama", "lmstudio") else "")
        if not key:
            self.test_result.setText("先填 Key")
            return
        self.test_result.setText("正在连接…")
        self.test_btn.setEnabled(False)
        try:
            cli = OpenAI(api_key=key, base_url=self.base_url.text().strip(), timeout=8)
            resp = cli.chat.completions.create(
                model=self.model.text().strip(),
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=8)
            sample = (resp.choices[0].message.content or "").strip()
            self.test_result.setText(f"连通成功：{sample[:20] or 'ok'}")
        except Exception as e:
            self.test_result.setText(f"失败：{str(e)[:80]}")
        finally:
            self.test_btn.setEnabled(True)

    def _open_dir(self):
        try:
            os.startfile(USER_DATA_DIR)
        except Exception as e:
            QMessageBox.warning(self, "打开失败", str(e))

    def _check_mic(self):
        try:
            import sounddevice as sd
            devices = sd.query_devices()
            inputs = [d for d in devices if d.get("max_input_channels", 0) > 0]
            if not inputs:
                self.device_label.setText("没有找到输入设备；语音输入可以先用键盘代替。")
                return
            default = sd.default.device[0]
            name = devices[default].get("name") if 0 <= default < len(devices) else inputs[0]["name"]
            self.device_label.setText(f"找到 {len(inputs)} 个麦克风，默认：{name}")
        except Exception as e:
            self.device_label.setText(f"检测失败（不影响文字对话）：{e}")

    def _test_speaker(self):
        try:
            from core import voice
            voice.speaker.set_enabled(True)
            voice.speaker.speak("你好，我是 Andy，语音已经可以用了。")
            self.device_label.setText("已发送一段试听；没声音就检查系统音量和输出设备。")
        except Exception as e:
            self.device_label.setText(f"试听失败：{e}")

    def values(self) -> dict:
        name = self.provider.currentData()
        return {
            "LLM_PROVIDER": name,
            f"{name.upper()}_BASE_URL": self.base_url.text().strip(),
            f"{name.upper()}_MODEL": self.model.text().strip(),
            f"{name.upper()}_API_KEY": self.api_key.text().strip(),
            # 兼容旧代码：默认 provider 是智谱时同步写 ZHIPU_*
            **({"ZHIPU_API_KEY": self.api_key.text().strip(),
                "ZHIPU_BASE_URL": self.base_url.text().strip(),
                "ZHIPU_CHAT_MODEL": self.model.text().strip()} if name == "zhipu" else {}),
        }

    def _save(self):
        try:
            ensure_dirs()
            path = save_env(self.values())
            QMessageBox.information(
                self, "已保存",
                f"配置已写入：\n{path}\n\n如果这次改了服务商，重启 Andy 后完全生效。")
            self.accept()
        except Exception as e:
            QMessageBox.warning(self, "保存失败", str(e))


def run_cli_setup() -> bool:
    """没有图形界面时的最小配置流程"""
    ensure_dirs()
    print("=== Andy 首次设置 ===")
    print("可选服务商：", ", ".join(LLM_PROVIDERS))
    name = input(f"服务商（默认 {LLM_PROVIDERS and 'zhipu'}）> ").strip() or "zhipu"
    if name not in LLM_PROVIDERS:
        print("未知服务商，用 zhipu")
        name = "zhipu"
    cfg = LLM_PROVIDERS[name]
    base = input(f"接口地址（默认 {cfg['base_url']}）> ").strip() or cfg["base_url"]
    model = input(f"模型名（默认 {cfg['model']}）> ").strip() or cfg["model"]
    key = ""
    if name not in ("ollama", "lmstudio"):
        key = input("API Key > ").strip()
    values = {
        "LLM_PROVIDER": name,
        f"{name.upper()}_BASE_URL": base,
        f"{name.upper()}_MODEL": model,
        f"{name.upper()}_API_KEY": key,
    }
    if name == "zhipu":
        values.update({"ZHIPU_API_KEY": key, "ZHIPU_BASE_URL": base,
                       "ZHIPU_CHAT_MODEL": model})
    path = save_env(values)
    print(f"已写入 {path}；重启后生效。")
    return True
