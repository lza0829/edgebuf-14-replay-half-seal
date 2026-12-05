# -*- coding: utf-8 -*-
"""同窗收口正例 —— ``replay_half_ok/`` 料袋全断言 + 拆键同票 + 真线程对撞。

题面铁律在本文件的落点：

- 开窗键与冲补键**拆开**、各自幂等，却指向同一窗号/票号；
- 连点同一开窗键只幂等回同一张窗票（窗仍开、云仍空），
  异键/空键再开一律 ``400 已有开窗``，连点开窗不得冒充同窗冲补；
- 冲补与窗收、云落同向同票收口（权威唯一 = 补传轨），
  冲补键重放不重复落云；
- 相邻窗各自立票、序段不串、云落按票分属；
- 8 线程同窗同时冲补，库约束 + 票态条件更新保证只有一张同票收口。

料袋 JSON 与本文件的直接 API 断言共用
:mod:`app.modules.料袋重放` 引擎，袋里演的就是测试断言的路径。
"""
from __future__ import annotations

import threading
from pathlib import Path

import pytest

from app.modules.料袋重放 import (
    袋名_ok,
    列用例,
    载用例,
    重放用例_http,
    校验用例,
)

CODE = "补传冲交错"
ok_用例路径 = 列用例(袋名_ok)


def _标准段(client) -> None:
    """清场后铺出：帧序 1..4 在环、水位钉在 4，再灌序 5..6。"""
    r = client.post("/api/清场归零")
    assert r.status_code == 200, r.text
    r = client.post("/api/灌一撮帧", json={"条数": 4})
    assert r.status_code == 200, r.text
    assert r.json()["情览"]["在环帧"] == 4
    r = client.post("/api/钉确认水位", json={})
    assert r.status_code == 200, r.text
    assert r.json()["已确认序"] == 4
    r = client.post("/api/灌一撮帧", json={"条数": 2})
    assert r.status_code == 200, r.text
    assert [f["序"] for f in r.json()["写入"]] == [5, 6]


# ---------------------------------------------------------------------------
# 1) replay_half_ok 整袋逐用例：声明式断言必须零失败
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("路径", ok_用例路径, ids=[p.stem for p in ok_用例路径])
def test_replay_ok料袋每个用例全断言通过(client, 路径: Path):
    case = 载用例(路径)
    tr = 重放用例_http(client, case)
    失败 = 校验用例(case, tr)
    assert not 失败, f"{路径.name} 核证失败：\n" + "\n".join(失败)


def test_ok料袋四个正例文件齐备且分主题():
    名 = {p.name for p in ok_用例路径}
    assert "同窗同票正例.json" in 名
    assert "连点开窗不冲补.json" in 名
    assert "交错提交失败闭.json" in 名
    assert "邻窗顺序同票不串.json" in 名


# ---------------------------------------------------------------------------
# 2) 开窗键 / 冲补键拆开、可同窗；连点开窗不冒充冲补
# ---------------------------------------------------------------------------


def test_开窗键冲补键拆开且同窗同票幂等(client):
    _标准段(client)

    # 第一次开窗：独立开窗键，立新窗票。
    r = client.post("/api/开补传窗", json={"开窗键": "py-split-open-1"})
    assert r.status_code == 200, r.text
    开1 = r.json()
    assert 开1["幂等重放"] is False
    assert 开1["起序"] == 5 and 开1["止序"] == 6
    窗号, 票号 = 开1["窗号"], 开1["票号"]
    assert 窗号 and 票号

    # 同开窗键连点：幂等回同一窗号/票号，不得新开窗、更不得被当成冲补。
    r = client.post("/api/开补传窗", json={"开窗键": "py-split-open-1"})
    assert r.status_code == 200, r.text
    开2 = r.json()
    assert 开2["幂等重放"] is True
    assert 开2["窗号"] == 窗号
    assert 开2["票号"] == 票号

    # 异键再开 / 空键再开：环内已有开窗口，一律失败闭。
    r = client.post("/api/开补传窗", json={"开窗键": "py-split-open-2"})
    assert r.status_code == 400
    assert "已有开窗" in r.json()["detail"]
    r = client.post("/api/开补传窗", json={"开窗键": ""})
    assert r.status_code == 400
    assert "已有开窗" in r.json()["detail"]

    # 开窗态同源快照：窗徽开=1、半截=0、云落 0（页上徽标与云落行数同源）。
    s = client.get("/api/同窗态势").json()
    assert s["核对位"] == "通过"
    assert s["错码"] == ""
    assert s["窗徽"]["开"] == 1
    assert s["窗徽"]["收"] == 0
    assert s["窗徽"]["半截"] == 0
    assert s["窗徽"]["当前窗号"] == 窗号
    assert s["云落行"] == 0
    assert s["情览"]["补传窗"] == 1
    assert s["情览"]["云落行"] == 0

    # 冲补用**另一个**键，指向同一窗号 → 与开窗同一张票收口。
    r = client.post(
        "/api/冲补一截", json={"窗号": 窗号, "冲补键": "py-split-charge-1"}
    )
    assert r.status_code == 200, r.text
    补1 = r.json()
    assert 补1["同窗收口"] is True
    assert 补1["权威"] == "补传轨"  # 唯一收口权威：跟补传轨侧
    assert 补1["票号"] == 票号
    assert 补1["窗号"] == 窗号
    assert 补1["落数"] == 2
    assert 补1["幂等重放"] is False

    # 同冲补键重放：回原回执，云落册不得重复落行。
    r = client.post(
        "/api/冲补一截", json={"窗号": 窗号, "冲补键": "py-split-charge-1"}
    )
    assert r.status_code == 200, r.text
    补2 = r.json()
    assert 补2["幂等重放"] is True
    assert 补2["票号"] == 票号
    assert 补2["落数"] == 2

    云落 = client.get("/api/列表/云落册").json()
    assert len(云落) == 2
    assert {y["票号"] for y in 云落} == {票号}
    assert sorted(y["序"] for y in 云落) == [5, 6]

    票们 = client.get("/api/列表/补传同票").json()
    assert len(票们) == 1
    票行 = 票们[0]
    assert 票行["票号"] == 票号
    assert 票行["窗号"] == 窗号
    assert 票行["态"] == "同收"
    assert 票行["权威"] == "补传轨"
    assert 票行["开窗键"] == "py-split-open-1"
    assert 票行["冲补键"] == "py-split-charge-1"
    assert 票行["云落数"] == 2
    assert 票行["水位前"] == 4

    窗们 = client.get("/api/列表/补传轨").json()
    assert len(窗们) == 1
    assert 窗们[0]["窗号"] == 窗号
    assert 窗们[0]["态"] == "收"
    assert 窗们[0]["票号"] == 票号

    核 = client.get("/api/缓核对").json()
    assert 核["核对位"] == "通过"
    assert 核["错码"] == ""
    assert 核["窗徽"]["半截"] == 0

    s2 = client.get("/api/同窗态势").json()
    assert s2["核对位"] == "通过"
    assert s2["窗徽"] == {
        "开": 0, "收": 1, "废": 0, "半截": 0,
        "当前窗号": "", "当前窗态": "",
    }
    assert s2["云落行"] == 2  # 窗徽与云落行数同源刷新


def test_相邻两窗序段与票号不串(client):
    _标准段(client)

    # W1 收 [5,6]
    r = client.post("/api/开补传窗", json={"开窗键": "py-adj-open-1"})
    w1 = r.json()
    assert r.status_code == 200
    r = client.post(
        "/api/冲补一截", json={"窗号": w1["窗号"], "冲补键": "py-adj-charge-1"}
    )
    assert r.status_code == 200 and r.json()["落数"] == 2

    # 再灌序 7,8，开邻窗 W2 收 [7,8]
    assert client.post("/api/灌一撮帧", json={"条数": 2}).status_code == 200
    r = client.post("/api/开补传窗", json={"开窗键": "py-adj-open-2"})
    assert r.status_code == 200, r.text
    w2 = r.json()
    assert w2["起序"] == 7 and w2["止序"] == 8
    r = client.post(
        "/api/冲补一截", json={"窗号": w2["窗号"], "冲补键": "py-adj-charge-2"}
    )
    assert r.status_code == 200 and r.json()["落数"] == 2

    云落 = client.get("/api/列表/云落册").json()
    assert len(云落) == 4
    按票 = {}
    for y in 云落:
        按票.setdefault(y["票号"], []).append(y["序"])
    assert sorted(按票[w1["票号"]]) == [5, 6]
    assert sorted(按票[w2["票号"]]) == [7, 8]

    票们 = {t["票号"]: t for t in client.get("/api/列表/补传同票").json()}
    assert 票们[w1["票号"]]["起序"] == 5
    assert 票们[w1["票号"]]["止序"] == 6
    assert 票们[w1["票号"]]["水位前"] == 4
    assert 票们[w2["票号"]]["起序"] == 7
    assert 票们[w2["票号"]]["止序"] == 8
    assert 票们[w2["票号"]]["水位前"] == 6

    核 = client.get("/api/缓核对").json()
    assert 核["核对位"] == "通过"
    assert 核["窗徽"]["半截"] == 0
    assert 核["情览"]["已确认序"] == 8
    assert 核["情览"]["环已用"] == 4  # 序1..4 仍在环，5..8 已落


# ---------------------------------------------------------------------------
# 3) 真线程对撞：同一开窗口被 8 个冲补键同时点
# ---------------------------------------------------------------------------


def test_八线程同窗冲补只一张同票收口(临时库):
    import app.db as db
    from app.modules import 边缓栈

    c = db.连接()
    try:
        边缓栈.初始化(c)
        边缓栈.清场归零(c)
        边缓栈.灌一撮帧(c, 4)
        边缓栈.钉确认水位(c)
        边缓栈.灌一撮帧(c, 2)
        开 = 边缓栈.开补传窗(c, "环-节甲", 开窗键="py-thread-charge-open")
    finally:
        c.close()
    窗号, 票号 = 开["窗号"], 开["票号"]

    结果 = {"ok": [], "rej": [], "exc": []}
    栅栏 = threading.Barrier(8)
    锁 = threading.Lock()

    def worker(i: int) -> None:
        栅栏.wait()
        cc = db.连接()
        try:
            try:
                cr = 边缓栈.冲补一截(
                    cc, 窗号, "环-节甲", 冲补键=f"py-thread-charge-{i:02d}"
                )
                with 锁:
                    结果["ok"].append((i, cr["票号"], cr["落数"]))
            except 边缓栈.边缓异常 as e:
                with 锁:
                    结果["rej"].append((i, str(e)))
        except Exception as e:  # 非业务异常（锁超时等）必须显式红
            with 锁:
                结果["exc"].append((i, f"{type(e).__name__}: {e}"))
        finally:
            cc.close()

    线程们 = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in 线程们:
        t.start()
    for t in 线程们:
        t.join(timeout=40)
    assert not [t for t in 线程们 if t.is_alive()], "对撞线程残留未结束"

    assert 结果["exc"] == [], 结果["exc"]
    assert len(结果["ok"]) == 1, f"应只有一个冲补收口成功：{结果['ok']}"
    i, 成票, 落数 = 结果["ok"][0]
    assert 成票 == 票号
    assert 落数 == 2
    assert len(结果["rej"]) == 7  # 其余 7 个竞争失败闭，不留半态

    c = db.连接()
    try:
        核 = 边缓栈.缓核对(c, "环-节甲")
        票行 = c.execute(
            "SELECT 态,权威,云落数 FROM 补传同票 WHERE 票号=?", (票号,)
        ).fetchone()
        窗行 = c.execute(
            "SELECT 态 FROM 补传轨 WHERE 窗号=?", (窗号,)
        ).fetchone()
        云总数 = c.execute("SELECT COUNT(*) FROM 云落册").fetchone()[0]
        云本票 = c.execute(
            "SELECT COUNT(*) FROM 云落册 WHERE 票号=?", (票号,)
        ).fetchone()[0]
    finally:
        c.close()

    assert 核["核对位"] == "通过"
    assert 核["错码"] == ""
    assert 票行["态"] == "同收"
    assert 票行["权威"] == "补传轨"
    assert 票行["云落数"] == 2
    assert 窗行["态"] == "收"
    assert 云总数 == 2 and 云本票 == 2
