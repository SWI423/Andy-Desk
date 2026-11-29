"""提醒提示音：默认自生成短铃，支持导入本地 wav/mp3/ogg/m4a。

放在 core 层，界面只负责选择文件与保存路径；播放失败不阻塞提醒气泡。
"""
from __future__ import annotations

import math
import os
import shutil
import struct
import time
import wave

from config import USER_DATA_DIR

SOUND_DIR = os.path.join(USER_DATA_DIR, "media", "ringtones")
DEFAULT_NAME = "andy_default.wav"
SUPPORTED = (".wav", ".mp3", ".ogg", ".m4a")


def _ensure_dir() -> str:
    os.makedirs(SOUND_DIR, exist_ok=True)
    return SOUND_DIR


def default_path() -> str:
    path = os.path.join(_ensure_dir(), DEFAULT_NAME)
    if not os.path.isfile(path):
        _write_default(path)
    return path


def _write_default(path: str) -> None:
    """两音上行短铃，约 0.5 秒，避免依赖任何外部音频资源。"""
    rate = 22050
    notes = ((880.0, 0.20), (1174.7, 0.28))
    frames = bytearray()
    for freq, seconds in notes:
        count = int(rate * seconds)
        for i in range(count):
            # 首尾淡入淡出，避免爆音
            env = min(1.0, i / (rate * 0.012), (count - i) / (rate * 0.04))
            val = int(12000 * env * math.sin(2 * math.pi * freq * i / rate))
            frames += struct.pack("<h", val)
    with wave.open(path, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(rate)
        fh.writeframes(bytes(frames))


def import_file(src: str) -> str:
    """把用户选的铃声复制到用户数据目录，返回新路径。"""
    src = os.path.abspath(src)
    if not os.path.isfile(src):
        raise FileNotFoundError(src)
    ext = os.path.splitext(src)[1].lower()
    if ext not in SUPPORTED:
        raise ValueError("只支持 wav / mp3 / ogg / m4a")
    _ensure_dir()
    safe = "".join(c if c.isalnum() or c in "._- " else "_"
                   for c in os.path.basename(src)).strip() or "ringtone"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    dst = os.path.join(SOUND_DIR, f"{stamp}_{safe}")
    shutil.copy2(src, dst)
    return dst


def play(path: str = "") -> bool:
    """播放提示音；path 为空用默认铃，'off' 表示静音。"""
    if str(path).strip().lower() == "off":
        return False
    target = path or default_path()
    if not os.path.isfile(target):
        target = default_path()
    try:
        if target.lower().endswith(".wav"):
            import winsound
            winsound.PlaySound(target, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return True
        return _play_with_pygame(target)
    except Exception:
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
            return True
        except Exception:
            return False


def _play_with_pygame(path: str) -> bool:
    try:
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        return True
    except Exception:
        return False


def label(path: str = "") -> str:
    """给界面显示当前铃声名。"""
    p = str(path or "").strip()
    if p.lower() == "off":
        return "已关闭"
    if not p:
        return "默认铃声"
    return os.path.basename(p)
