"""静态检查打包产物是否依赖“本机额外安装”的 DLL。

背景：PyInstaller onedir 会把 Python 依赖塞进 _internal，但 conda 环境里的
DLL 分散在 Library\\bin 等目录；漏收时本机照跑（因为本机有），换干净机器才炸。
本脚本不改任何文件，只回答一个问题：

    产物导入的每个 DLL，是否都能由「_internal 自带」或「Windows 系统目录」满足？

用法：
    python scripts/check_package_deps.py            # 默认 dist/Andy
    python scripts/check_package_deps.py dist/Andy

退出码：0=全部可满足；1=存在可疑依赖（打印清单）。
"""
from __future__ import annotations

import ctypes
import glob
import os
import sys

import pefile

# Windows API Set：目录里没有实体文件，由 apisetschema 在加载时映射到真实实现。
# 常见于 python310.dll、Qt6Core.dll、vccorlib140.dll 的导入表。
API_SET_PREFIXES = ("api-ms-win-", "ext-ms-")

ROOTS = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"),
         os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "SysWOW64")]


def system_dll_names() -> set[str]:
    names: set[str] = set()
    for root in ROOTS:
        try:
            for name in os.listdir(root):
                if name.lower().endswith((".dll", ".drv", ".ocx")):
                    names.add(name.lower())
        except OSError:
            continue
    return names


def api_set_resolvable(name: str) -> bool:
    """API Set 能否被当前系统解析；解析不了才会在干净机器上真缺。"""
    try:
        ctypes.WinDLL(name)
        return True
    except OSError:
        return False


def iter_binaries(root: str):
    for ext in ("*.exe", "*.dll", "*.pyd"):
        yield from glob.glob(os.path.join(root, "**", ext), recursive=True)


def imports_of(path: str) -> set[str]:
    pe = pefile.PE(path, fast_load=True)
    try:
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
        names: set[str] = set()
        for attr in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
            for entry in getattr(pe, attr, []) or []:
                if entry.dll:
                    names.add(entry.dll.decode("utf-8", "replace").lower())
        return names
    finally:
        pe.close()


def main(argv: list[str]) -> int:
    root = argv[1] if len(argv) > 1 else os.path.join("dist", "Andy")
    if not os.path.isdir(root):
        print(f"[FAIL] 找不到产物目录：{root}（先跑 packaging/build.ps1）")
        return 1

    bundled = {os.path.basename(p).lower() for p in iter_binaries(root)}
    system = system_dll_names()
    print(f"产物目录：{os.path.abspath(root)}")
    print(f"包内二进制：{len(bundled)} 个；系统 DLL 名单：{len(system)} 个")

    scanned = 0
    risky: dict[str, set[str]] = {}
    api_sets: dict[str, set[str]] = {}
    for path in iter_binaries(root):
        rel = os.path.relpath(path, root)
        try:
            names = imports_of(path)
        except Exception as exc:  # 损坏/非 PE 文件不该让整轮中断
            print(f"[SKIP] {rel}: {exc}")
            continue
        scanned += 1
        for name in names:
            if name in bundled or name in system:
                continue
            if name.startswith(API_SET_PREFIXES):
                api_sets.setdefault(name, set()).add(rel)
                continue
            risky.setdefault(name, set()).add(rel)

    print(f"实际解析：{scanned} 个文件")
    if api_sets:
        ok = [n for n in api_sets if api_set_resolvable(n)]
        bad = [n for n in api_sets if n not in ok]
        print(f"API Set 导入：{len(api_sets)} 个，本机可解析 {len(ok)} 个")
        for name in bad:
            risky.setdefault(name, set()).update(api_sets[name])
        if bad:
            print(f"  其中 {len(bad)} 个本机也解析不了：{', '.join(sorted(bad))}")

    if not risky:
        print("[PASS] 所有导入 DLL 都能由 _internal、系统目录或系统 API Set 满足")
        return 0

    print(f"[WARN] {len(risky)} 个 DLL 既不在包内、也不在系统目录：")
    for name, users in sorted(risky.items()):
        sample = ", ".join(sorted(users)[:3])
        more = "" if len(users) <= 3 else f" …共 {len(users)} 处"
        print(f"  - {name}  <- {sample}{more}")
    print("这些是干净机器上最可能缺的东西；补进 spec 的 binaries 后重打包再跑本脚本。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
