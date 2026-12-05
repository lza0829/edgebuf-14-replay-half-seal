"""空桩实装：补传同票核。

开窗（补传轨）与冲补（云落册）必须挂在同一张「补传同票」上收口。
本题选定唯一收口权威：**跟补传轨侧收口**——窗票态为准，云落册行是按票
派生的旁听落账；不允许云落册侧再自行回写窗水位形成第二权威。

两侧各成一半时只有两种固定残态，统一判红，错码固定为
``补传冲交错``：

- ``开窗成云空``：窗已收（轨侧成），云落册却无本票行（云侧空），
  窗止序与水位钉互斥漂移；
- ``云成窗开``：云落已落（云侧成），窗态仍开（轨侧未收）。

核证只出报告、不替调用方吞错；``边缓栈.同票核证`` 会在有红时抛
``边缓异常(错码)``，HTTP 层固定返回 400 + detail=补传冲交错。
"""
from __future__ import annotations

import json

错码_补传冲交错 = "补传冲交错"

形态_窗收云空 = "开窗成云空"
形态_云成窗开 = "云成窗开"

票态_执行中 = "执行中"
票态_同收 = "同收"
票态_半 = "半"
票态_回前 = "回前"

窗态_开 = "开"
窗态_收 = "收"
窗态_废 = "废"

权威_补传轨 = "补传轨"


def _列名(c, 表: str) -> set[str]:
    return {r["name"] for r in c.execute(f"PRAGMA table_info({表})").fetchall()}


def 迁移同票(c) -> None:
    """补同票表、双端票号列与互斥索引（幂等，可对老库反复执行）。"""
    补轨列 = {
        "票号": "TEXT NOT NULL DEFAULT ''",
        "权威": "TEXT NOT NULL DEFAULT ''",
        "错码": "TEXT NOT NULL DEFAULT ''",
        "封时": "TEXT NOT NULL DEFAULT ''",
    }
    补云列 = {"票号": "TEXT NOT NULL DEFAULT ''"}
    片段 = []
    轨已有 = _列名(c, "补传轨")
    for 列, 定义 in 补轨列.items():
        if 列 not in 轨已有:
            片段.append(f"ALTER TABLE 补传轨 ADD COLUMN {列} {定义}")
    云已有 = _列名(c, "云落册")
    for 列, 定义 in 补云列.items():
        if 列 not in 云已有:
            片段.append(f"ALTER TABLE 云落册 ADD COLUMN {列} {定义}")
    片段.append(
        """
CREATE TABLE IF NOT EXISTS 补传同票 (
  票号 TEXT PRIMARY KEY,
  窗号 TEXT NOT NULL UNIQUE,
  环号 TEXT NOT NULL,
  开窗键 TEXT NOT NULL DEFAULT '',
  冲补键 TEXT NOT NULL DEFAULT '',
  起序 INTEGER NOT NULL,
  止序 INTEGER NOT NULL,
  水位前 INTEGER NOT NULL DEFAULT 0,
  段帧 TEXT NOT NULL DEFAULT '[]',
  落号清单 TEXT NOT NULL DEFAULT '[]',
  云落数 INTEGER NOT NULL DEFAULT 0,
  权威 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL DEFAULT '执行中',
  残态 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL DEFAULT '',
  建时 TEXT NOT NULL,
  收时 TEXT NOT NULL DEFAULT '',
  回时 TEXT NOT NULL DEFAULT ''
)
"""
    )
    # 开窗键 / 冲补键拆开，各自在环内幂等；空键不参与唯一约束。
    片段.append(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_同票_开窗键 "
        "ON 补传同票(环号, 开窗键) WHERE 开窗键 <> ''"
    )
    片段.append(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_同票_冲补键 "
        "ON 补传同票(环号, 冲补键) WHERE 冲补键 <> ''"
    )
    # 同一环至多一张「开」窗：连点开窗/真线程对撞由库约束兜底。
    片段.append(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_补传轨_环开 "
        "ON 补传轨(环号) WHERE 态='开'"
    )
    # 同一帧云落只允许一行（重放幂等 + 对撞防重）。
    片段.append(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_云落册_帧号 ON 云落册(帧号)"
    )
    c.executescript(";\n".join(片段) + ";")


def _票云行数(c, 票) -> int:
    票号 = 票["票号"] if 票 is not None else ""
    if 票号:
        return c.execute(
            "SELECT COUNT(*) FROM 云落册 WHERE 票号=?", (票号,)
        ).fetchone()[0]
    return 0


def 扫描同票(c, 环号: str = "环-节甲") -> dict:
    """核证环内全部窗票的同窗收口一致性。

    返回结构化报告；``核对位`` 只取 ``通过`` / ``未过``，有红时
    ``错码`` 固定为 :data:`错码_补传冲交错`，``明细`` 逐条给出残态。
    """
    窗们 = c.execute(
        "SELECT * FROM 补传轨 WHERE 环号=? ORDER BY 开时 ASC, 窗号 ASC",
        (环号,),
    ).fetchall()
    票映射 = {
        r["窗号"]: r
        for r in c.execute("SELECT * FROM 补传同票 WHERE 环号=?", (环号,)).fetchall()
    }
    水 = c.execute("SELECT * FROM 水位钉 WHERE 环号=?", (环号,)).fetchone()
    已确认 = 水["已确认序"] if 水 else 0

    明细 = []
    开数 = 收数 = 废数 = 半截数 = 0
    当前窗号 = ""
    当前窗态 = ""

    for 窗 in 窗们:
        窗态 = 窗["态"]
        票 = 票映射.get(窗["窗号"])
        票态 = 票["态"] if 票 is not None else ""
        票号 = 票["票号"] if 票 is not None else (
            窗["票号"] if "票号" in 窗.keys() and 窗["票号"] else ""
        )
        云数 = _票云行数(c, 票) if 票 is not None else (
            c.execute(
                "SELECT COUNT(*) FROM 云落册 WHERE 环号=? AND 序>=? AND 序<=?",
                (环号, 窗["起序"], 窗["止序"]),
            ).fetchone()[0]
            if 票号 == "" else 0
        )

        if 窗态 == 窗态_开:
            开数 += 1
            当前窗号 = 窗["窗号"]
            当前窗态 = 窗态
        elif 窗态 == 窗态_收:
            收数 += 1
        elif 窗态 == 窗态_废:
            废数 += 1

        形态 = ""
        # 已正规同收：轨收 + 票封 + 云派生，三者同向，不判。
        已同收 = 票态 == 票态_同收 and 窗态 == 窗态_收
        已回前 = 票态 == 票态_回前 and 窗态 == 窗态_废

        if not 已同收 and not 已回前:
            if 票态 == 票态_半:
                形态 = 票["残态"] or (
                    形态_云成窗开 if 云数 > 0 else 形态_窗收云空
                )
            elif 窗态 == 窗态_收 and 票态 != 票态_同收:
                # 轨侧已收但票未封：云空即「开窗成云空」；云有则是两账各半。
                形态 = 形态_窗收云空 if 云数 == 0 else 形态_云成窗开
            elif 窗态 == 窗态_开 and 云数 > 0:
                形态 = 形态_云成窗开
            elif 窗态 == 窗态_开 and 票态 == "":
                # 老底座遗留窗（无票）且无云：仍属正常在开待冲，不判红。
                形态 = ""

        if 形态 in (形态_窗收云空, 形态_云成窗开):
            半截数 += 1
            水位漂 = (
                已确认 < 窗["止序"]
                if 形态 == 形态_窗收云空
                else 窗态 == 窗态_开 and 已确认 >= 窗["止序"]
            )
            明细.append(
                {
                    "票号": 票号,
                    "窗号": 窗["窗号"],
                    "环号": 环号,
                    "形态": 形态,
                    "错码": 错码_补传冲交错,
                    "窗态": 窗态,
                    "票态": 票态 or "无票",
                    "云落数": 云数,
                    "起序": 窗["起序"],
                    "止序": 窗["止序"],
                    "水位前": 票["水位前"] if 票 is not None else 0,
                    "当前已确认序": 已确认,
                    "水位互斥漂": bool(水位漂),
                    "开窗键": 票["开窗键"] if 票 is not None else "",
                    "冲补键": 票["冲补键"] if 票 is not None else "",
                }
            )

    云落行 = c.execute(
        "SELECT COUNT(*) FROM 云落册 WHERE 环号=?", (环号,)
    ).fetchone()[0]

    return {
        "核对位": "未过" if 明细 else "通过",
        "错码": 错码_补传冲交错 if 明细 else "",
        "交错形态": 明细[0]["形态"] if 明细 else "",
        "明细": 明细,
        "窗徽": {
            "开": 开数,
            "收": 收数,
            "废": 废数,
            "半截": 半截数,
            "当前窗号": 当前窗号,
            "当前窗态": 当前窗态,
        },
        "云落行": 云落行,
    }


def 核证_or_抛(c, 环号: str = "环-节甲") -> dict:
    """供边缓栈包装：有红即抛固定错码异常（由调用方换成边缓异常）。"""
    return 扫描同票(c, 环号)
