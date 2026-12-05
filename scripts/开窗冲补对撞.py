#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开窗冲补对撞 —— replay_half_ok / replay_half_torn 两袋一键重放。

用法（在仓库根 /workspace 下）：

    python3 scripts/开窗冲补对撞.py            # 重放两袋 + 真线程同窗对撞
    python3 scripts/开窗冲补对撞.py --bag ok # 只重放 replay_half_ok
    python3 scripts/开窗冲补对撞.py --no-thread

每袋用例都走与线上一致的 HTTP API（FastAPI TestClient），由
``app.modules.料袋重放`` 按 JSON 步骤驱动并按 ``期望.断言`` 核证；
末尾再跑一组 8 线程同环连点开窗/冲补对撞，验证原子同票收口下
不落「窗收云空 / 云成窗开」。任一核证失败则退出码 1。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

# 脚本位于 <仓库根>/scripts/，后端包在 <仓库根>/backend。
脚本目录 = Path(__file__).resolve().parent
仓库根 = 脚本目录.parent
sys.path.insert(0, str(仓库根 / "backend"))

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass

# 每次一键重放使用全新临时库；必须在 import app.db 之前设置。
_数据目录 = Path(tempfile.mkdtemp(prefix="edgebuf-replay-half-"))
os.environ["数据目录"] = str(_数据目录)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.modules import 边缓栈  # noqa: E402
from app.modules.料袋重放 import (  # noqa: E402
    袋名_ok,
    袋名_torn,
    重放袋,
    找料袋,
)

绿 = "\033[32m"
红 = "\033[31m"
黄 = "\033[33m"
重置 = "\033[0m"


def _印(色: str, 文: str) -> None:
    print(f"{色}{文}{重置}")


def 重放料袋段(client, 袋名: str) -> list[str]:
    失败总: list[str] = []
    目录 = 找料袋(袋名)
    print()
    _印(黄, f"=== 料袋 {袋名}  ({目录}) ===")
    结果 = 重放袋(client, 袋名)
    for r in 结果:
        标记 = f"{绿}PASS{重置}" if not r["失败"] else f"{红}FAIL{重置}"
        print(f"  [{标记}] {r['文件']}  《{r['用例']}》  步骤 {len(r['轨迹'].步)}")
        for 项 in r["失败"]:
            失败总.append(f"[{r['袋']}/{r['文件']}] {项}")
            print(f"      {红}✗ {项}{重置}")
    if not 结果:
        失败总.append(f"料袋 {袋名} 没有任何用例 JSON")
        _印(红, f"  ✗ 料袋 {袋名} 为空")
    return 失败总


def 真线程对撞() -> dict:
    """8 线程栅栏齐发：各自连点开窗 + 冲补，验同票原子收口。"""
    print()
    _印(黄, "=== 真线程开窗/冲补对撞（8 线程同环）===")
    from app.db import 连接

    c = 连接()
    try:
        边缓栈.清场归零(c)
        边缓栈.灌一撮帧(c, 4)
        边缓栈.钉确认水位(c)
        边缓栈.灌一撮帧(c, 2)
    finally:
        c.close()

    报告 = {"成功": [], "预期拒绝": [], "异常": []}
    栅栏 = threading.Barrier(8)
    锁 = threading.Lock()

    def worker(i: int) -> None:
        try:
            栅栏.wait(timeout=15)
        except threading.BrokenBarrierError:
            pass
        c = 连接()
        try:
            try:
                r = 边缓栈.开补传窗(c, "环-节甲", 开窗键=f"th-open-{i:02d}")
            except 边缓栈.边缓异常 as e:
                with 锁:
                    报告["预期拒绝"].append((i, f"开窗:{e}"))
                return
            窗号 = r["窗号"]
            time.sleep(0.002 * (i % 3))  # 放大开窗/冲补交错窗口
            try:
                cr = 边缓栈.冲补一截(
                    c, 窗号, "环-节甲", 冲补键=f"th-charge-{i:02d}"
                )
            except 边缓栈.边缓异常 as e:
                with 锁:
                    报告["预期拒绝"].append((i, f"冲补:{e}"))
                return
            with 锁:
                报告["成功"].append((i, 窗号, cr["票号"], cr["落数"]))
        except Exception as e:  # 锁等待/ SQLite 锁等非业务异常必须显式红
            with 锁:
                报告["异常"].append((i, f"{type(e).__name__}: {e}"))
        finally:
            c.close()

    线程们 = [threading.Thread(target=worker, args=(i,), name=f"对撞{i}") for i in range(8)]
    for t in 线程们:
        t.start()
    for t in 线程们:
        t.join(timeout=40)
    残留活 = [t.name for t in 线程们 if t.is_alive()]
    if 残留活:
        报告["异常"].append((-1, f"线程未结束:{残留活}"))

    c = 连接()
    try:
        核 = 边缓栈.缓核对(c, "环-节甲")
        情 = 边缓栈.情览(c)
        票们 = [dict(r) for r in c.execute("SELECT 票号,态,权威,云落数 FROM 补传同票")]
    finally:
        c.close()

    通过 = (
        not 报告["异常"]
        and len(报告["成功"]) == 1
        and 核["核对位"] == "通过"
        and 核["错码"] == ""
        and 情["补传窗"] == 0
        and 情["云落行"] == 2
        and all(t["态"] == "同收" and t["权威"] == "补传轨" for t in 票们 if t["态"] != "回前")
    )
    报告["核"] = {"核对位": 核["核对位"], "错码": 核["错码"], "窗徽": 核["窗徽"]}
    报告["情览"] = {"补传窗": 情["补传窗"], "云落行": 情["云落行"], "已确认序": 情["已确认序"]}
    报告["通过"] = 通过
    for i, 窗号, 票号, 落数 in 报告["成功"]:
        print(f"  [{绿}收口{重置}] 线程{i} 窗={窗号} 票={票号} 落={落数}")
    print(f"  预期失败闭 {len(报告['预期拒绝'])} 例（已有开窗/竞争拒绝）")
    for i, e in 报告["预期拒绝"][:8]:
        print(f"      - 线程{i}: {e}")
    for i, e in 报告["异常"]:
        _印(红, f"  ✗ 线程{i} 非预期异常: {e}")
    print(
        f"  核证：核对位={核['核对位']} 错码={核['错码'] or '无'} "
        f"窗徽={核['窗徽']} 情览={报告['情览']}"
    )
    _印(绿 if 通过 else 红, f"  线程对撞结论：{'同向同票收口，全绿' if 通过 else '出现半态/异常，判红'}")
    return 报告


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="开窗冲补对撞：两袋一键重放")
    parser.add_argument("--bag", choices=["ok", "torn", "all"], default="all")
    parser.add_argument("--no-thread", action="store_true", help="跳过真线程对撞")
    args = parser.parse_args(argv)

    print("=" * 72)
    print(" Edgebuf · 14-replay-half-seal · 开窗冲补对撞一键重放")
    print(f" 临时库：{_数据目录 / '边缓.db'}")
    print("=" * 72)

    失败: list[str] = []
    with TestClient(app) as client:
        袋序 = []
        if args.bag in ("ok", "all"):
            袋序.append(袋名_ok)
        if args.bag in ("torn", "all"):
            袋序.append(袋名_torn)
        for 袋名 in 袋序:
            失败.extend(重放料袋段(client, 袋名))

    线程通过 = True
    if args.bag == "all" and not args.no_thread:
        报告 = 真线程对撞()
        线程通过 = 报告["通过"]
        if not 线程通过:
            失败.append("真线程对撞未达一致收口")

    print()
    print("=" * 72)
    if 失败 or not 线程通过:
        _印(红, f"重放结论：红 —— {len(失败)} 条核证失败")
        for f in 失败:
            print(f"  ✗ {f}")
        print("=" * 72)
        return 1
    _印(绿, "重放结论：绿 —— replay_half_ok 正例全过，replay_half_torn 残态均先红后回前、再同窗收口转绿；线程对撞一致。")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
