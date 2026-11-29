"""
Andy（Baymax_pro） 配置中心
- APP_DIR = 程序目录（开发时是仓库根目录，打包后是 exe 所在目录）
- USER_DATA_DIR = 用户数据目录（数据库/日志/配置/能力），升级 exe 不覆盖
- 密钥走 .env（不入库）
"""

import os
import shutil
import sys

from dotenv import load_dotenv

# ================= 一、路径解耦（P3-1）=================

def _app_dir() -> str:
    """程序目录：PyInstaller 下取 exe 所在目录，源码运行取本文件所在目录"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


APP_DIR = _app_dir()
# 先读程序目录的 .env，用户目录可通过 ANDY_HOME 覆盖（ANDY_HOME 本身也可以写在这里）
load_dotenv(os.path.join(APP_DIR, ".env"))


def _default_user_data_dir() -> str:
    if getattr(sys, "frozen", False):
        base = os.getenv("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "Andy")
    # 源码运行沿用仓库根目录，保证 data/ logs/ 路径不变
    return APP_DIR


USER_DATA_DIR = os.path.abspath(os.getenv("ANDY_HOME") or _default_user_data_dir())
# 用户目录的 .env 优先级更高（向导写入这里，升级 exe 不丢）
load_dotenv(os.path.join(USER_DATA_DIR, ".env"), override=True)

# 兼容旧变量名：老代码/文档里出现的 BASE_DIR 仍指向程序目录
BASE_DIR = APP_DIR

RESOURCES_DIR = os.path.join(APP_DIR, "resources")
DATA_DIR = os.path.join(USER_DATA_DIR, os.getenv("DATA_DIR", "data"))
LOG_DIR = os.path.join(USER_DATA_DIR, os.getenv("LOG_DIR", "logs"))
DB_PATH = os.path.join(DATA_DIR, "baymax.db")
CAPABILITIES_DIR = os.path.join(USER_DATA_DIR, "capabilities")
USER_ENV_PATH = os.path.join(USER_DATA_DIR, ".env")

# 旧版把 mcp_servers.json 放在仓库根目录；新版优先 capabilities/mcp/servers.json
MCP_CAPABILITY_PATH = os.path.join(CAPABILITIES_DIR, "mcp", "servers.json")
MCP_LEGACY_PATH = os.path.join(USER_DATA_DIR, "mcp_servers.json")


def _default_mcp_config() -> str:
    env_path = os.getenv("MCP_CONFIG_PATH", "").strip()
    if env_path:
        return env_path if os.path.isabs(env_path) else os.path.join(USER_DATA_DIR, env_path)
    if os.path.isfile(MCP_CAPABILITY_PATH):
        return MCP_CAPABILITY_PATH
    return MCP_LEGACY_PATH


MCP_CONFIG_PATH = _default_mcp_config()


def _default_asr_model() -> str:
    env_dir = os.getenv("ASR_MODEL_DIR", "").strip()
    candidates = []
    if env_dir:
        candidates.append(env_dir if os.path.isabs(env_dir) else os.path.join(USER_DATA_DIR, env_dir))
    candidates += [
        os.path.join(USER_DATA_DIR, "models", "vosk-model-small-cn-0.22"),
        os.path.join(APP_DIR, "models", "vosk-model-small-cn-0.22"),
    ]
    for path in candidates:
        if os.path.isdir(path):
            return path
    return candidates[0] if candidates else ""


# === 智谱 AI（默认在线 provider）===
ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY", "")
ZHIPU_BASE_URL = os.getenv("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
ZHIPU_CHAT_MODEL = os.getenv("ZHIPU_CHAT_MODEL", "glm-4-flash")
ZHIPU_EMBED_MODEL = os.getenv("ZHIPU_EMBED_MODEL", "embedding-3")

# === 日志 ===
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# === 应用参数 ===
APP_NAME = "Andy"
SESSION_ID = os.getenv("SESSION_ID", "default")   # 单用户，先用固定会话
MAX_TOOL_ROUNDS = 4                               # 工具循环上限，防死循环
HISTORY_LIMIT = 6                                 # L1 工作记忆保留轮数
CONTEXT_TOKEN_BUDGET = 2500                       # 记忆注入部分 token 上限（估算）

# === 记忆检索（embedding + 关键词混合）===
EMBED_ENABLED = (os.getenv("EMBED_ENABLED", "1").lower() not in ("0", "false", "off")
                 and bool(ZHIPU_API_KEY))
EMBED_MODEL = ZHIPU_EMBED_MODEL                   # embedding-3，实测输出 2048 维
EMBED_BATCH = int(os.getenv("EMBED_BATCH", "16"))         # 批量向量化条数
EMBED_TOPK = int(os.getenv("EMBED_TOPK", "10"))           # 向量侧候选条数
EMBED_MIN_SCORE = float(os.getenv("EMBED_MIN_SCORE", "0.10"))   # 中心化余弦下限（本地语料标定）
EMBED_MARGIN = float(os.getenv("EMBED_MARGIN", "0.06"))   # 只保留靠近最高分的候选
EMBED_BACKFILL_MAX = int(os.getenv("EMBED_BACKFILL_MAX", "400"))  # 单次后台补向量上限
RRF_K = int(os.getenv("RRF_K", "60"))                     # RRF 平滑常数
KEYWORD_TOPK = int(os.getenv("KEYWORD_TOPK", "10"))       # 关键词侧候选条数
EMBED_MIN_CORPUS = int(os.getenv("EMBED_MIN_CORPUS", "8"))      # 少于这么多条时不做去均值
EMBED_SMALL_SCORE = float(os.getenv("EMBED_SMALL_SCORE", "0.45"))  # 小语料下未中心化的余弦下限
RECENCY_HALF_LIFE_DAYS = float(os.getenv("RECENCY_HALF_LIFE_DAYS", "120"))  # 记忆衰减半衰期
RECENCY_MIN_WEIGHT = float(os.getenv("RECENCY_MIN_WEIGHT", "0.35"))         # 衰减下限，避免老事彻底消失
RECALL_SIM_GATE = float(os.getenv("RECALL_SIM_GATE", "0.80"))               # 只保留接近最高语义分的候选
RECALL_INTENT_BOOST = float(os.getenv("RECALL_INTENT_BOOST", "0.08"))       # 问句与内容同主题时的小幅加权

# === 模型层（P2-5）：OpenAI 兼容，可切本地 ===
def _provider_from_env(name: str, default_base: str, default_model: str):
    upper = name.upper().replace("-", "_")
    return {
        "name": name,
        "base_url": os.getenv(f"{upper}_BASE_URL", default_base),
        "api_key": os.getenv(f"{upper}_API_KEY", ""),
        "model": os.getenv(f"{upper}_MODEL", default_model),
    }


LLM_PROVIDERS = {
    "zhipu": {"name": "zhipu", "base_url": ZHIPU_BASE_URL,
              "api_key": ZHIPU_API_KEY, "model": ZHIPU_CHAT_MODEL},
    "openai": _provider_from_env("openai", "https://api.openai.com/v1", "gpt-4o-mini"),
    "ollama": _provider_from_env("ollama", "http://127.0.0.1:11434/v1", "qwen2.5:7b"),
    "lmstudio": _provider_from_env("lmstudio", "http://127.0.0.1:1234/v1", "local-model"),
}
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "zhipu").strip().lower()
LLM_FALLBACK = os.getenv("LLM_FALLBACK", "").strip().lower()
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "90"))

# === MCP 扩展（外部工具）===
MCP_ENABLED = os.getenv("MCP_ENABLED", "1").lower() not in ("0", "false", "off")
MCP_TIMEOUT = float(os.getenv("MCP_TIMEOUT", "20"))        # 单次请求超时（秒）
MCP_MAX_TOOLS = int(os.getenv("MCP_MAX_TOOLS", "24"))     # 最多暴露给模型的 MCP 工具数
MCP_ALLOW_WRITE = os.getenv("MCP_ALLOW_WRITE", "0").lower() in ("1", "true", "on")

# === 工具权限（P2-1）===
# read 自动放行；write_local/execute/network 逐次确认；account 默认拒绝
PERMISSION_LEVELS = ("read", "write_local", "execute", "network", "account")


def _perm_policy() -> dict:
    policy = {"read": "allow", "write_local": "confirm",
              "execute": "confirm", "network": "confirm", "account": "deny"}
    raw = os.getenv("PERMISSION_POLICY", "").strip()
    for part in raw.split(","):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key, value = key.strip(), value.strip().lower()
        if key in policy and value in ("allow", "confirm", "deny"):
            policy[key] = value
    return policy


PERMISSION_POLICY = _perm_policy()


def _tool_permissions() -> dict:
    """按工具覆盖权限：TOOL_PERMISSIONS=task_create:confirm,web_fetch:read"""
    overrides = {}
    raw = os.getenv("TOOL_PERMISSIONS", "").strip()
    for part in raw.split(","):
        if ":" not in part:
            continue
        tool, level = part.split(":", 1)
        tool, level = tool.strip(), level.strip().lower()
        if tool and level in ("allow", "confirm", "deny"):
            overrides[tool] = level
    return overrides


TOOL_PERMISSIONS = _tool_permissions()
# ask = 弹窗/终端确认；auto = 受信任脚本与自动化测试（审计里记 auto）
APPROVAL_MODE = os.getenv("ANDY_APPROVAL_MODE", "ask").strip().lower()

# === 浏览器只读（P2-3）===
BROWSER_ALLOWED_DOMAINS = tuple(
    d.strip().lower() for d in os.getenv(
        "BROWSER_ALLOWED_DOMAINS",
        "docs.python.org,developer.mozilla.org,github.com,learn.microsoft.com,"
        "zhihu.com,csdn.net,juejin.cn,baike.baidu.com,open.bigmodel.cn"
    ).split(",") if d.strip())
BROWSER_ALLOW_LOCAL = os.getenv("BROWSER_ALLOW_LOCAL", "0").lower() in ("1", "true", "on")
BROWSER_TIMEOUT = float(os.getenv("BROWSER_TIMEOUT", "15"))
BROWSER_MAX_BYTES = int(os.getenv("BROWSER_MAX_BYTES", str(3 * 1024 * 1024)))
BROWSER_MAX_CHARS = int(os.getenv("BROWSER_MAX_CHARS", "4000"))
BROWSER_BROWSER_EXE = os.getenv("BROWSER_BROWSER_EXE", "").strip()

# === 定时例程（P2-6）===
ROUTINE_ENABLED = os.getenv("ROUTINE_ENABLED", "1").lower() not in ("0", "false", "off")
QUIET_HOURS = os.getenv("QUIET_HOURS", "23:00-07:30").strip()
ROUTINE_TICK_SECONDS = int(os.getenv("ROUTINE_TICK_SECONDS", "60"))

# === 语音输入（ASR，离线）===
# Vosk 中文小模型：models/vosk-model-small-cn-0.22（约 42MB，需单独下载）
ASR_ENABLED = os.getenv("ASR_ENABLED", "1").lower() not in ("0", "false", "off")
ASR_MODEL_DIR = _default_asr_model()
ASR_SAMPLE_RATE = int(os.getenv("ASR_SAMPLE_RATE", "16000"))
ASR_BLOCK_SIZE = int(os.getenv("ASR_BLOCK_SIZE", "4000"))
ASR_MAX_SECONDS = int(os.getenv("ASR_MAX_SECONDS", "30"))

# === 语音播报（TTS）===
TTS_ENABLED = os.getenv("TTS_ENABLED", "0").lower() in ("1", "true", "on")
# TTS_VOICE 留空 = 按文本语言自动选（中文 ZH / 英文 EN）；填了则强制使用该音色
TTS_VOICE = os.getenv("TTS_VOICE", "").strip()
TTS_VOICE_ZH = os.getenv("TTS_VOICE_ZH", "zh-CN-YunxiNeural")   # 中文男声
TTS_VOICE_ZH_TW = os.getenv("TTS_VOICE_ZH_TW", "zh-TW-HsiaoChenNeural")
TTS_VOICE_EN = os.getenv("TTS_VOICE_EN", "en-US-BrianMultilingualNeural")  # 自动模式英文音色
TTS_VOICE_EN_GB = os.getenv("TTS_VOICE_EN_GB", "en-GB-RyanNeural")
TTS_VOICE_EN_CA = os.getenv("TTS_VOICE_EN_CA", "en-CA-LiamNeural")
TTS_VOICE_EN_HK = os.getenv("TTS_VOICE_EN_HK", "en-HK-SamNeural")
TTS_VOICE_EN_US = os.getenv("TTS_VOICE_EN_US", "en-US-BrianMultilingualNeural")
TTS_RATE = os.getenv("TTS_RATE", "+0%")                         # 强制音色时的语速
TTS_RATE_ZH = os.getenv("TTS_RATE_ZH", "+0%")
TTS_RATE_EN = os.getenv("TTS_RATE_EN", "+0%")
TTS_PITCH = os.getenv("TTS_PITCH", "+0Hz")                      # 强制音色时的音调
TTS_PITCH_ZH = os.getenv("TTS_PITCH_ZH", "+0Hz")
TTS_PITCH_EN = os.getenv("TTS_PITCH_EN", "+0Hz")
TTS_VOLUME = os.getenv("TTS_VOLUME", "+0%")
TTS_MAX_CHARS = int(os.getenv("TTS_MAX_CHARS", "240"))          # 单次播报上限，避免长回答念太久
TTS_CHUNK_CHARS = int(os.getenv("TTS_CHUNK_CHARS", "80"))       # 兼容旧配置；当前整段合成不再分句
TTS_SAPI_RATE = int(os.getenv("TTS_SAPI_RATE", "175"))          # pyttsx3 兜底语速
TTS_SAPI_VOLUME = float(os.getenv("TTS_SAPI_VOLUME", "0.9"))

# === 领域定义（三线）===
DOMAINS = {
    "study": "学习",
    "work": "工作",
    "life": "生活",
}
DOMAIN_KEYS = list(DOMAINS.keys())


def ensure_dirs():
    """确保运行目录存在"""
    for path in (USER_DATA_DIR, DATA_DIR, LOG_DIR, CAPABILITIES_DIR):
        os.makedirs(path, exist_ok=True)
    for sub in ("mcp", "skills", "recipes", "plugins"):
        os.makedirs(os.path.join(CAPABILITIES_DIR, sub), exist_ok=True)


def migrate_legacy_data() -> list:
    """
    旧版把数据放在 exe 旁边（便携模式）。切到用户目录后，首次启动把旧库/配置搬过去。
    只复制、不删除；已有同名文件则跳过。
    """
    moved = []
    if os.path.normcase(APP_DIR) == os.path.normcase(USER_DATA_DIR):
        return moved
    for name in ("data", "logs"):
        src = os.path.join(APP_DIR, name)
        dst = os.path.join(USER_DATA_DIR, name)
        if not os.path.isdir(src):
            continue
        os.makedirs(dst, exist_ok=True)
        for root, _dirs, files in os.walk(src):
            rel = os.path.relpath(root, src)
            target_dir = dst if rel == "." else os.path.join(dst, rel)
            os.makedirs(target_dir, exist_ok=True)
            for filename in files:
                target = os.path.join(target_dir, filename)
                if os.path.exists(target):
                    continue
                try:
                    shutil.copy2(os.path.join(root, filename), target)
                    moved.append(target)
                except OSError:
                    continue
    return moved


def check_config() -> bool:
    """当前 provider 的关键配置是否就绪"""
    try:
        from core import llm  # 延迟导入，避免 config ←→ llm 循环
        return llm.configured()
    except Exception:
        return bool(ZHIPU_API_KEY)


def paths_report() -> dict:
    return {
        "app_dir": APP_DIR,
        "user_data_dir": USER_DATA_DIR,
        "data_dir": DATA_DIR,
        "log_dir": LOG_DIR,
        "db_path": DB_PATH,
        "capabilities_dir": CAPABILITIES_DIR,
        "mcp_config": MCP_CONFIG_PATH,
        "frozen": bool(getattr(sys, "frozen", False)),
    }


if __name__ == "__main__":
    ensure_dirs()
    print("=== Andy配置检查 ===")
    for key, value in paths_report().items():
        print(f"{key}: {value}")
    print(f"智谱 API Key: {'已配置' if ZHIPU_API_KEY else '未配置'}")
    print(f"对话 provider: {LLM_PROVIDER} / "
          f"{LLM_PROVIDERS.get(LLM_PROVIDER, LLM_PROVIDERS['zhipu'])['model']}")
    print(f"数据库: {DB_PATH}")
    print(f"领域: {DOMAINS}")
    print(f"权限策略: {PERMISSION_POLICY}")
