# -*- coding: utf-8 -*-
"""半截拉起 —— 先半截拉起红，再同窗收口绿。

覆盖：

- 两种固定残态（``开窗成云空`` / ``云成窗开``）经 ``POST /api/注入半截``
  确定性造出后：缓核对 ``核对位=未过`` 且错码固定为
  ``补传冲交错``，``GET /api/同票核`` 固定 400 detail=补传冲交错；
- ``POST /api/半截拉起`` 只做**按票补偿回前**：撤本票云落、复帧、
  水位回到执行前，窗徽与云落都回到执行前值；旧窗留 ``废``、旧票
  留 ``回前``，旧开窗键禁止复用；
- 全新拆键再开再冲 → 新窗号/新票号、同窗同票转绿（先红后绿序列）；
- ``replay_half_torn/邻窗半截票禁串.json`` 整袋零失败（邻窗半截票不串）；
- 底座经典 ``/api/半截清缓`` 清残态也由同一个拉起入口复帧转绿，
  且全程不造假窗收绿、不造假云落。
"""
from __future__ import annotations

import pytest

from app.modules.补传同票核 import 错码_补传冲交错 as CODE
from app.modules.料袋重放 import (
    袋名_torn,
    载用例,
    找料袋,
    重放用例_http,
    校验用例,
)

两形态 = [
    pytest.param("开窗成云空", "a", 0, id="开窗成云空"),
    pytest.param("云成窗开", "b", 2, id="云成窗开"),
]


def _铺标准段(client) -> None:
    assert client.post("/api/清场归零").status_code == 200
    assert client.post("/api/灌一撮帧", json={"条数": 4}).status_code == 200
    r = client.post("/api/钉确认水位", json={})
    assert r.status_code == 200 and r.json()["已确认序"] == 4
    assert client.post("/api/灌一撮帧", json={"条数": 2}).status_code == 200


def _找行(client, 表: str, **条件) -> dict:
    rows = client.get(f"/api/列表/{表}").json()
    for row in rows:
        if all(row.get(k) == v for k, v in 条件.items()):
            return row
    raise AssertionError(f"列表 {表} 中找不到 {条件}；现有 {rows}")


@pytest.mark.parametrize("形态,后缀,注入落数", 两形态)
def test_残态核红_拉起回前_换新键收口转绿(client, 形态, 后缀, 注入落数):
    _铺标准段(client)
    旧键 = f"py-pull-{后缀}-open-1"

    r = client.post("/api/开补传窗", json={"开窗键": 旧键})
    assert r.status_code == 200, r.text
    开 = r.json()
    旧窗号, 旧票号 = 开["窗号"], 开["票号"]

    # --- 1) 确定性注入半截残态 ---------------------------------------
    r = client.post("/api/注入半截", json={"形态": 形态, "窗号": 旧窗号})
    assert r.status_code == 200, r.text
    注 = r.json()
    assert 注["注入"] is True
    assert 注["形态"] == 形态
    assert 注["错码"] == CODE
    assert 注["窗号"] == 旧窗号
    assert 注["票号"] == 旧票号
    assert 注["落数"] == 注入落数

    # 行级残态：A 窗已收但本票云 0；B 云已落 2 行但窗仍开。
    窗行 = _找行(client, "补传轨", 窗号=旧窗号)
    票行 = _找行(client, "补传同票", 票号=旧票号)
    assert 票行["态"] == "半"
    assert 票行["残态"] == 形态
    assert 票行["错码"] == CODE
    if 形态 == "开窗成云空":
        assert 窗行["态"] == "收"
        assert 窗行["错码"] == CODE
        assert 票行["云落数"] == 0
    else:
        assert 窗行["态"] == "开"
        assert 票行["云落数"] == 2

    云本行 = [
        y for y in client.get("/api/列表/云落册").json() if y["票号"] == 旧票号
    ]
    assert len(云本行) == 注入落数

    # --- 2) 缓核对必须可断言为未过 + 固定错码 + 形态 + 窗徽半截 ------
    核 = client.get("/api/缓核对").json()
    assert 核["核对位"] == "未过"
    assert 核["错码"] == CODE
    assert 核["交错形态"] == 形态
    assert 核["窗徽"]["半截"] == 1
    assert 核["窗徽"]["当前窗号"] == (旧窗号 if 形态 == "云成窗开" else "")
    明细 = [d for d in 核["同票明细"] if d["票号"] == 旧票号]
    assert len(明细) == 1
    assert 明细[0]["形态"] == 形态
    assert 明细[0]["错码"] == CODE
    assert 明细[0]["水位前"] == 4
    # A 不改水位（停在执行前 4，与窗止序 6 漂）；B 云侧把水位推进到段尾 6。
    assert 明细[0]["当前已确认序"] == (4 if 形态 == "开窗成云空" else 6)
    assert 明细[0]["水位互斥漂"] is True

    # 同源态势快照：页上窗徽/云落行与核证同批一致。
    势 = client.get("/api/同窗态势").json()
    assert 势["核对位"] == "未过"
    assert 势["错码"] == CODE
    assert 势["交错形态"] == 形态
    assert 势["窗徽"] == 核["窗徽"]
    assert 势["云落行"] == 注入落数

    # 独立核证入口：有红即 400，detail 固定可断言。
    r = client.get("/api/同票核")
    assert r.status_code == 400
    assert r.json()["detail"] == CODE

    # --- 3) 半截拉起：只回前补偿，绝不假绿/假云落 --------------------
    r = client.post("/api/半截拉起", json={"环号": "环-节甲"})
    assert r.status_code == 200, r.text
    拉 = r.json()
    assert 拉["拉起"] is True
    assert 拉["红"] is True
    assert 拉["错码"] == CODE
    assert len(拉["回前"]) == 1
    回 = 拉["回前"][0]
    assert 回["形态"] == 形态
    assert 回["错码"] == CODE
    assert 回["窗号"] == 旧窗号
    assert 回["票号"] == 旧票号
    assert 回["水位回到"] == 4
    if 形态 == "云成窗开":
        assert len(回["撤云落行"]) == 2
        assert len(回["复帧"]) == 2
    else:
        assert 回["撤云落行"] == []
        assert 回["复帧"] == []

    # 拉起瞬间窗徽与云落双双回到执行前（铺段后基线：窗0/云0/水4/环6）。
    览 = 拉["情览"]
    assert 览["补传窗"] == 0
    assert 览["云落行"] == 0
    assert 览["已确认序"] == 4
    assert 览["环已用"] == 6
    assert 览["在环帧"] == 6
    assert 拉["核对位"] == "通过"  # 补偿后核证已齐

    # 旧两端名称留废：窗废、票回前、云落账清空。
    assert _找行(client, "补传轨", 窗号=旧窗号)["态"] == "废"
    assert _找行(client, "补传同票", 票号=旧票号)["态"] == "回前"
    assert _找行(client, "补传同票", 票号=旧票号)["错码"] == CODE
    assert client.get("/api/列表/云落册").json() == []

    核后 = client.get("/api/缓核对").json()
    assert 核后["核对位"] == "通过"
    assert 核后["错码"] == ""

    # 旧开窗键属清缓半截两端相关名，禁止复用冒充新窗。
    r = client.post("/api/开补传窗", json={"开窗键": 旧键})
    assert r.status_code == 400
    assert "禁止复用" in r.json()["detail"]

    # --- 4) 全新拆键再走一次正规同窗收口 → 先红之后再绿 -------------
    新键 = f"py-pull-{后缀}-redo-open"
    r = client.post("/api/开补传窗", json={"开窗键": 新键})
    assert r.status_code == 200, r.text
    新开 = r.json()
    assert 新开["窗号"] != 旧窗号
    assert 新开["票号"] != 旧票号
    assert 新开["起序"] == 5 and 新开["止序"] == 6  # 水位回前，同段重开
    新窗号, 新票号 = 新开["窗号"], 新开["票号"]

    r = client.post(
        "/api/冲补一截",
        json={"窗号": 新窗号, "冲补键": f"py-pull-{后缀}-redo-charge"},
    )
    assert r.status_code == 200, r.text
    补 = r.json()
    assert 补["同窗收口"] is True
    assert 补["权威"] == "补传轨"
    assert 补["票号"] == 新票号
    assert 补["落数"] == 2
    assert 补["票号"] != 旧票号

    末核 = client.get("/api/缓核对").json()
    assert 末核["核对位"] == "通过"
    assert 末核["错码"] == ""
    assert 末核["窗徽"]["半截"] == 0
    assert 末核["窗徽"]["收"] == 1
    assert 末核["窗徽"]["废"] == 1  # 旧窗留废，新窗收
    assert 末核["情览"]["云落行"] == 2
    assert 末核["情览"]["补传窗"] == 0
    assert 末核["情览"]["已确认序"] == 6


def test_邻窗半截票禁串料袋整袋零失败(client):
    路径 = 找料袋(袋名_torn) / "邻窗半截票禁串.json"
    case = 载用例(路径)
    tr = 重放用例_http(client, case)
    失败 = 校验用例(case, tr)
    assert not 失败, "邻窗半截票禁串料袋核证失败：\n" + "\n".join(失败)


def test_经典半截清缓_同一拉起入口复帧转绿(client):
    _铺标准段(client)  # 6 帧在环、水位确认到 4

    r = client.post("/api/半截清缓", json={"环号": "环-节甲"})
    assert r.status_code == 200, r.text
    清 = r.json()
    assert 清["半截"] is True
    assert 清["环已用"] == 0
    assert 清["水位仍确认"] == 4

    核 = client.get("/api/缓核对").json()
    assert 核["核对位"] == "未过"  # 核证未齐 → 核对位可断言为未过
    assert 核["半截脏"] is True
    # 清缓不是同票交错：同票核证本身无红，入口不应抛错。
    assert client.get("/api/同票核").status_code == 200

    r = client.post("/api/半截拉起", json={"环号": "环-节甲"})
    assert r.status_code == 200, r.text
    拉 = r.json()
    assert 拉["红"] is False
    assert 拉["回前"] == []
    assert 拉["清缓回滚"]["复帧"] == 6
    assert 拉["清缓回滚"]["环已用"] == 6
    assert 拉["核对位"] == "通过"
    assert 拉["情览"]["在环帧"] == 6
    assert 拉["情览"]["环已用"] == 6
    assert 拉["情览"]["云落行"] == 0

    核后 = client.get("/api/缓核对").json()
    assert 核后["核对位"] == "通过"
    assert 核后["半截脏"] is False
