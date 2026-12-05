# -*- coding: utf-8 -*-
"""开窗成云空 —— 固定错码、两袋分放、一键重放与本形态的独立核证。

本文件专门钉死第一种 torn 形态 ``开窗成云空``（窗已收、云落册却空）：

1. ``replay_half_ok/`` 与 ``replay_half_torn/`` 两个料袋目录分放，
   且 ``开窗成云空.json`` 与 ``云成窗开.json`` 是两个独立用例文件；
2. 错码常量 ``补传冲交错`` 从实装模块导入并与 HTTP 400 detail 完全一致
   （固定可断言，不允许散落在字符串里）；
3. ``replay_half_torn/开窗成云空.json`` 经共享引擎重放，声明式断言零失败；
4. 直接 API + 行级断言复现「窗收云空」→ 核红 → 拉起回前（窗徽/云落
   回到执行前）→ 换新键同窗收口转绿；
5. ``scripts/开窗冲补对撞.py`` 一键脚本（两袋 + 真线程对撞）子进程退出码 0。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.modules.补传同票核 import (
    错码_补传冲交错 as CODE,
    形态_窗收云空,
    形态_云成窗开,
)
from app.modules.料袋重放 import (
    袋名_ok,
    袋名_torn,
    找料袋,
    载用例,
    重放用例_http,
    校验用例,
)

仓库根 = Path(__file__).resolve().parents[2]
脚本 = 仓库根 / "scripts" / "开窗冲补对撞.py"
A袋文件 = 找料袋(袋名_torn) / "开窗成云空.json"
B袋文件 = 找料袋(袋名_torn) / "云成窗开.json"


def test_固定错码常量可导入且字面固定():
    assert CODE == "补传冲交错"
    assert 形态_窗收云空 == "开窗成云空"
    assert 形态_云成窗开 == "云成窗开"


def test_两袋分放且两形态各自独立成文件():
    ok目录 = 找料袋(袋名_ok)
    torn目录 = 找料袋(袋名_torn)
    assert ok目录.is_dir() and torn目录.is_dir()
    assert ok目录 != torn目录  # 两袋分放
    assert ok目录 == 仓库根 / "replay_half_ok"
    assert torn目录 == 仓库根 / "replay_half_torn"

    assert A袋文件.is_file()
    assert B袋文件.is_file()
    assert A袋文件 != B袋文件  # 两种 torn 形状分文件，不混在一个用例里

    a = 载用例(A袋文件)
    b = 载用例(B袋文件)
    assert a["形态"] == "开窗成云空"
    assert b["形态"] == "云成窗开"
    assert a["袋"] == 袋名_torn and b["袋"] == 袋名_torn
    # 正例袋不得混入残态形态用例。
    for p in ok目录.glob("*.json"):
        assert 载用例(p).get("形态", "") not in (形态_窗收云空, 形态_云成窗开)


def test_开窗成云空料袋重放零失败(client):
    case = 载用例(A袋文件)
    tr = 重放用例_http(client, case)
    失败 = 校验用例(case, tr)
    assert not 失败, "开窗成云空料袋核证失败：\n" + "\n".join(失败)


def test_开窗成云空_行级残态_红_回前_转绿(client):
    # 标准段：序 1..4 在环、水位确认 4；序 5..6 为待补段。
    assert client.post("/api/清场归零").status_code == 200
    assert client.post("/api/灌一撮帧", json={"条数": 4}).status_code == 200
    assert client.post("/api/钉确认水位", json={}).status_code == 200
    assert client.post("/api/灌一撮帧", json={"条数": 2}).status_code == 200

    r = client.post("/api/开补传窗", json={"开窗键": "py-a-direct-open"})
    assert r.status_code == 200, r.text
    开 = r.json()
    窗号, 票号 = 开["窗号"], 开["票号"]

    # 确定性造出 A 形态：轨侧窗收、票半、云侧一行未派生、水位停在 4。
    r = client.post(
        "/api/注入半截", json={"形态": "开窗成云空", "窗号": 窗号}
    )
    assert r.status_code == 200, r.text
    assert r.json()["错码"] == CODE
    assert r.json()["落数"] == 0

    窗行 = next(
        w for w in client.get("/api/列表/补传轨").json() if w["窗号"] == 窗号
    )
    票行 = next(
        t for t in client.get("/api/列表/补传同票").json() if t["票号"] == 票号
    )
    水行 = client.get("/api/列表/水位钉").json()[0]
    assert 窗行["态"] == "收"
    assert 窗行["错码"] == CODE
    assert 票行["态"] == "半"
    assert 票行["残态"] == "开窗成云空"
    assert 票行["错码"] == CODE
    assert 票行["云落数"] == 0
    assert 票行["水位前"] == 4
    assert 水行["已确认序"] == 4  # 执行前水位未被云侧推进 → 与窗止序 6 互斥漂

    云本票 = [
        y for y in client.get("/api/列表/云落册").json() if y["票号"] == 票号
    ]
    assert 云本票 == []  # 窗已收、云落册却空 —— 题面缺陷的精确形状

    # 核对位未过且错码固定可断言；核证端点 400 detail 逐字相等。
    核 = client.get("/api/缓核对").json()
    assert 核["核对位"] == "未过"
    assert 核["错码"] == CODE
    assert 核["交错形态"] == "开窗成云空"
    明细 = 核["同票明细"][0]
    assert 明细["窗号"] == 窗号 and 明细["票号"] == 票号
    assert 明细["水位互斥漂"] is True

    r = client.get("/api/同票核")
    assert r.status_code == 400
    assert r.json()["detail"] == CODE

    # 拉起：回前补偿，窗徽与云落双双回到执行前。
    r = client.post("/api/半截拉起", json={})
    assert r.status_code == 200, r.text
    拉 = r.json()
    assert 拉["红"] is True and 拉["错码"] == CODE
    assert 拉["回前"][0]["形态"] == "开窗成云空"
    assert 拉["回前"][0]["窗号"] == 窗号
    assert 拉["回前"][0]["票号"] == 票号
    assert 拉["情览"]["补传窗"] == 0
    assert 拉["情览"]["云落行"] == 0
    assert 拉["情览"]["已确认序"] == 4
    assert 拉["情览"]["环已用"] == 6

    assert (
        next(
            w for w in client.get("/api/列表/补传轨").json() if w["窗号"] == 窗号
        )["态"]
        == "废"
    )
    assert (
        next(
            t for t in client.get("/api/列表/补传同票").json() if t["票号"] == 票号
        )["态"]
        == "回前"
    )

    # 旧开窗键封禁；全新拆键重开重冲 → 同窗收口绿，且新名不复用。
    r = client.post("/api/开补传窗", json={"开窗键": "py-a-direct-open"})
    assert r.status_code == 400 and "禁止复用" in r.json()["detail"]

    r = client.post("/api/开补传窗", json={"开窗键": "py-a-redo-open"})
    assert r.status_code == 200, r.text
    新 = r.json()
    assert 新["窗号"] != 窗号 and 新["票号"] != 票号
    r = client.post(
        "/api/冲补一截",
        json={"窗号": 新["窗号"], "冲补键": "py-a-redo-charge"},
    )
    assert r.status_code == 200, r.text
    补 = r.json()
    assert 补["同窗收口"] is True and 补["权威"] == "补传轨" and 补["落数"] == 2

    末 = client.get("/api/缓核对").json()
    assert 末["核对位"] == "通过"
    assert 末["错码"] == ""
    assert 末["情览"]["云落行"] == 2
    assert 末["情览"]["已确认序"] == 6


def test_一键脚本_两袋加线程对撞退出码零():
    """scripts/开窗冲补对撞.py 不带参数即题面要求的一键重放。"""
    assert 脚本.is_file()
    环境 = dict(os.environ)
    环境["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        [sys.executable, str(脚本)],
        cwd=str(仓库根),
        env=环境,
        capture_output=True,
        text=True,
        timeout=240,
    )
    assert proc.returncode == 0, (
        f"一键脚本退出码 {proc.returncode}\n--- stdout ---\n{proc.stdout}\n"
        f"--- stderr ---\n{proc.stderr}"
    )
    assert "replay_half_ok" in proc.stdout
    assert "replay_half_torn" in proc.stdout
    assert "开窗成云空.json" in proc.stdout
    assert "云成窗开.json" in proc.stdout
    assert "线程对撞结论：同向同票收口，全绿" in proc.stdout
    assert "重放结论：绿" in proc.stdout
    # 七个用例全部 PASS（彩色码不影响文件名匹配）。
    assert proc.stdout.count("PASS") >= 7
