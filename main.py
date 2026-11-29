"""
Andy（Baymax_pro） 主入口
用法:
    python main.py              启动桌面窗口
    python main.py --cli        终端对话（无 GUI 时可用）
    python main.py --selftest   无人值守自检：窗口起 3 秒后自动退出
    python main.py --setup      首次启动向导（填 Key / 选模型 / 测设备）
"""

import argparse
import atexit
import sys

from config import check_config, ensure_dirs, migrate_legacy_data, paths_report
from console import logger


def health_report():
    logger.info("--- 模块健康检查 ---")
    ok_all = True
    for name, importer in (
        ("对话核心", "core.brain"),
        ("模型层", "core.llm"),
        ("记忆模块", "core.memory"),
        ("任务模块", "core.tasks"),
        ("调度模块", "core.scheduler"),
        ("工具系统", "core.tools"),
        ("权限闸门", "core.permissions"),
        ("审计日志", "core.audit"),
        ("能力目录", "core.capabilities"),
        ("定时例程", "core.routine"),
        ("浏览器只读", "core.browser"),
        ("桌面操作", "core.desktop_ops"),
        ("数据库", "core.db"),
        ("向量层", "core.embedding"),
        ("MCP 客户端", "core.mcp_client"),
        ("语音层", "core.voice"),
        ("语音输入", "core.asr"),
    ):
        try:
            mod = __import__(importer, fromlist=["health_check"])
            ok = mod.health_check()
            logger.info(f"{name}: {'OK' if ok else 'FAIL'}")
            ok_all = ok_all and ok
        except Exception as e:
            logger.info(f"{name}: FAIL ({e})")
            ok_all = False
    logger.info(f"模型配置: {'OK' if check_config() else '缺少 API Key（运行 --setup 配置）'}")
    from core import asr, llm
    asr_ok, asr_why = asr.model_available()
    logger.info("语音输入模型: %s", "已就绪" if asr_ok else asr_why)
    st = llm.describe()
    logger.info("当前模型: %s / %s%s", st["provider"], st["model"],
                f"（已降级到兜底）" if st["degraded"] else "")
    return ok_all


def _cli_confirm_tool(tool: str, level: str, args: dict) -> bool:
    """终端模式下写/执行/联网逐次确认"""
    from core import audit, permissions
    print(f"\n[权限确认] {tool} · {permissions.label(level)}\n"
          f"参数（已脱敏）：{audit.redact(args or {})}")
    try:
        return input("允许执行？(y/N) > ").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False


def _cli_confirm_mcp(server: str, tool: str, args: dict) -> bool:
    """终端模式下写入型 MCP 工具必须逐次确认"""
    print(f"\n[MCP 写入请求] {server} / {tool}\n参数：{args}")
    try:
        return input("允许执行？(y/N) > ").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False


def run_cli(voice_on: bool = False):
    from core import tasks, voice
    from core.agent_runtime import AgentRuntime
    from core.profile import get_user_name
    name = get_user_name()
    if voice_on:
        voice.speaker.set_enabled(True)
    print(f"Andy CLI{' · ' + name if name else ''}。输入 exit 退出。")
    print(tasks.overview_text())

    streamed = {"chars": 0}

    def on_event(event):
        kind = event.get("type")
        if kind == "text_delta":
            text = event.get("text", "")
            streamed["chars"] += len(text)
            print(text, end="", flush=True)
        elif kind == "tool_start":
            print(f"\n[工具] {event.get('name', '')} …", end="", flush=True)
        elif kind == "tool_result":
            mark = "OK" if event.get("ok", True) else "失败"
            print(f" -> {mark}", flush=True)
        elif kind == "approval_request":
            print(f"\n[等待确认] {event.get('server', '')} / {event.get('name', '')}", flush=True)
        elif kind == "done":
            reply = (event.get("reply") or "").strip()
            if reply and not streamed["chars"] and not event.get("error"):
                print(reply, flush=True)
            if event.get("cancelled"):
                print("\n[已停止生成]", flush=True)
        elif kind == "error":
            print(f"\n[错误] {event.get('message', '')}", flush=True)

    runtime = AgentRuntime(on_event=on_event)
    while True:
        try:
            text = input("\n你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text in ("exit", "quit"):
            break
        if not text:
            continue
        if voice_on:
            voice.speaker.stop()
        res = runtime.run(text)
        print()
        if res.get("turn_id"):
            print(f"[轨迹] turn_id={res['turn_id']} "
                  f"{res.get('duration_ms', 0)}ms "
                  f"（logs/trajectory.jsonl）")
        if voice_on and not res.get("error") and not res.get("cancelled"):
            voice.speaker.speak(res.get("reply", ""))


def _apply_app_icon(app) -> None:
    """窗口与任务栏图标：开发态取仓库 resources/，打包态取 sys._MEIPASS/resources"""
    import os
    from PyQt6.QtGui import QIcon
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    for name in ("andy_icon.ico", "andy_icon.png"):
        path = os.path.join(base, "resources", name)
        if os.path.isfile(path):
            app.setWindowIcon(QIcon(path))
            return
    logger.warning("[main] 没找到应用图标（resources/andy_icon.*）")


def run_gui(selftest: bool = False, setup: bool = False):
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    from desktop.main_window import BaymaxWindow
    from desktop.theme import STYLE

    app = QApplication(sys.argv)
    app.setApplicationName("Baymax")
    app.setStyleSheet(STYLE)
    _apply_app_icon(app)

    # 首次启动向导：缺 Key 或还没建档时先问一句，不让人对着空窗口猜
    from desktop.wizard import SetupWizard, needs_setup
    if setup or (not selftest and needs_setup()):
        wizard = SetupWizard()
        if wizard.exec() != wizard.DialogCode.Accepted and not setup:
            logger.info("用户跳过了首次设置，进入只读/离线可用模式")

    window = BaymaxWindow()
    window.show()

    if selftest:
        import os
        from config import LOG_DIR
        from core import desktop_ops
        logger.info("桌面控件点击: %s",
                    "OK" if desktop_ops.uiautomation_available() else "不可用（uiautomation 缺失）")
        shot = os.path.join(LOG_DIR, "selftest_window.png")

        def capture():
            window.grab().save(shot)
            logger.info(f"自检截图已保存: {shot}")

        QTimer.singleShot(1500, capture)
        QTimer.singleShot(3500, app.quit)
        logger.info("自检模式：窗口已显示，3.5 秒后自动退出")

    sys.exit(app.exec())


def _install_startup_trace():
    """排查启动卡死：ANDY_TRACE_STARTUP=1 时每 N 秒把所有线程栈写进 logs/startup_trace.txt"""
    import faulthandler
    import os
    from config import LOG_DIR
    if os.getenv("ANDY_TRACE_STARTUP", "").lower() not in ("1", "true", "on"):
        return None
    os.makedirs(LOG_DIR, exist_ok=True)
    stream = open(os.path.join(LOG_DIR, "startup_trace.txt"), "a", encoding="utf-8")
    seconds = int(os.getenv("ANDY_TRACE_SECONDS", "25"))
    faulthandler.dump_traceback_later(seconds, repeat=True, file=stream)
    return stream


def main():
    parser = argparse.ArgumentParser(description="Andy · 三线管理助手")
    parser.add_argument("--cli", action="store_true", help="终端模式")
    parser.add_argument("--selftest", action="store_true", help="窗口自检后自动退出")
    parser.add_argument("--setup", action="store_true", help="首次设置向导")
    parser.add_argument("--voice", action="store_true", help="终端模式下开启语音播报")
    parser.add_argument("--lang", default=None,
                        help="回复语种：auto/zh-CN/zh-TW/en-US/en-GB/en-CA/en-HK")
    parser.add_argument("--voice-mode", default=None,
                        help="朗读音色：follow/zh-CN/zh-TW/en-US/en-GB/en-CA/en-HK/sapi")
    args = parser.parse_args()

    _install_startup_trace()
    logger.info("=" * 44)
    logger.info("Andy（Baymax_pro） 启动")
    logger.info("=" * 44)
    ensure_dirs()
    from config import paths_report
    info = paths_report()
    logger.info("程序目录: %s", info["app_dir"])
    logger.info("用户数据: %s", info["user_data_dir"])
    moved = migrate_legacy_data()
    if moved:
        logger.info("已从旧目录迁移 %s 个文件到用户数据目录", len(moved))
    from core import db, capabilities
    logger.info("初始化数据库…")
    db.init_db()
    logger.info("准备能力目录…")
    capabilities.ensure_layout(seed=True)
    logger.info("读取用户档案…")
    from core.profile import ensure_first_user
    boot = ensure_first_user()
    logger.info(f"用户档案：{boot['name']}（{'新建' if boot['created'] else '已存在'}）")

    from config import EMBED_ENABLED, EMBED_MODEL
    from core import memory
    if EMBED_ENABLED:
        missing = memory.missing_vector_count()
        logger.info(f"向量检索：{EMBED_MODEL}，待补 {missing} 条")
        memory.kick_backfill()
    else:
        logger.info("向量检索已关闭（EMBED_ENABLED=0），使用关键词检索")

    from core import mcp_client, permissions
    if args.cli:
        mcp_client.set_confirm_callback(_cli_confirm_mcp)
        # 权限闸门在 CLI 下用终端输入；桌面窗口会换成弹窗
        permissions.set_confirm(_cli_confirm_tool)
    mcp_client.start_all()
    atexit.register(mcp_client.shutdown)
    from core import voice
    atexit.register(voice.speaker.shutdown)
    if args.lang:
        voice.set_language_mode(args.lang)
        logger.info(f"语种：{voice.language_label()}")
    if args.voice_mode:
        voice.set_voice_mode(args.voice_mode)
        logger.info(f"音色：{voice.voice_label()}")
    if not args.cli or args.voice:
        voice.speaker.warmup()
    st = mcp_client.get_manager().status()
    if not st["enabled"]:
        logger.info("MCP：已关闭（MCP_ENABLED=0）")
    elif not st["configured"]:
        logger.info("MCP：未配置 mcp_servers.json，仅使用内置工具")
    else:
        logger.info("MCP：%s 个 server，%s 个工具", len(st["servers"]), len(st["tools"]))
        for err in st["errors"]:
            logger.warning("MCP 连接失败：%s", err)

    health_report()

    if args.cli:
        run_cli(voice_on=args.voice)
    else:
        run_gui(selftest=args.selftest, setup=args.setup)


if __name__ == "__main__":
    main()
