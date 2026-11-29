"""
打包产物冒烟（P3-6）
用法：python scripts/smoke_package.py [--exe dist/Andy/Andy.exe]
做四件事：
1) 确认 exe 存在、版本信息可读
2) 用临时 ANDY_HOME 启动 --selftest（不碰真实用户数据）
3) 等进程退出，检查数据库/日志/截图是否落在 ANDY_HOME
4) 输出 PASS/FAIL 清单，失败返回 1
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" | {detail}" if detail else ""))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", default=os.path.join(ROOT, "dist", "Andy", "Andy.exe"))
    parser.add_argument("--timeout", type=int, default=240)  # 首次启动要过杀软扫描，放宽
    args = parser.parse_args()

    exe = os.path.abspath(args.exe)
    check("打包产物存在", os.path.isfile(exe), exe)
    if not os.path.isfile(exe):
        print("\n先构建：pwsh packaging/build.ps1")
        return 1

    check("程序目录含 _internal", os.path.isdir(os.path.join(os.path.dirname(exe), "_internal")))
    size_mb = sum(os.path.getsize(os.path.join(r, f))
                  for r, _d, fs in os.walk(os.path.dirname(exe)) for f in fs) / 1024 / 1024
    print(f"      产物体积 {size_mb:.1f} MB")

    home = tempfile.mkdtemp(prefix="andy_smoke_")
    env = dict(os.environ)
    env["ANDY_HOME"] = home
    env.pop("ANDY_APPROVAL_MODE", None)
    print(f"      临时用户目录 {home}")

    started = time.time()
    try:
        proc = subprocess.run([exe, "--selftest"], env=env, timeout=args.timeout,
                              capture_output=True)
        code = proc.returncode
        elapsed = time.time() - started
        check("自检进程正常退出", code == 0, f"exit={code} {elapsed:.1f}s")
        if code != 0:
            tail = (proc.stderr or b"")[-500:].decode("utf-8", "ignore")
            print("      stderr:", tail)
    except subprocess.TimeoutExpired:
        check("自检进程正常退出", False, f"超过 {args.timeout}s 未退出")

    db = os.path.join(home, "data", "baymax.db")
    log = os.path.join(home, "logs", "baymax.log")
    shot = os.path.join(home, "logs", "selftest_window.png")
    caps = os.path.join(home, "capabilities", "recipes", "morning_brief.yaml")

    check("数据库落在 ANDY_HOME", os.path.isfile(db),
          f"{os.path.getsize(db) if os.path.isfile(db) else 0} bytes")
    check("日志落在 ANDY_HOME", os.path.isfile(log),
          f"{os.path.getsize(log) if os.path.isfile(log) else 0} bytes")
    check("自检截图生成", os.path.isfile(shot),
          f"{os.path.getsize(shot) if os.path.isfile(shot) else 0} bytes")
    check("能力目录已播种", os.path.isfile(caps))
    check("数据未写回 exe 目录",
          not os.path.isdir(os.path.join(os.path.dirname(exe), "data")))

    if os.path.isfile(log):
        with open(log, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        check("日志里有 17 个模块健康检查",
              text.count(": OK") >= 17, f"OK 次数 {text.count(': OK')}")
        check("启动成功标记", "启动" in text and "当前模型" in text)

    shutil.rmtree(home, ignore_errors=True)

    total = len(RESULTS)
    failed = [r for r in RESULTS if not r[1]]
    print("\n" + "=" * 46)
    print(f"合计 {total} 项，通过 {total - len(failed)}，失败 {len(failed)}")
    for name, _, detail in failed:
        print(f"  ✗ {name} | {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
