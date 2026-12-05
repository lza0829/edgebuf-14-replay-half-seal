"""边侧遥测缓冲主链。"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from app.modules.补传同票核 import 迁移同票, 扫描同票
from app.modules.云落哈希对拍 import 对拍云落
from app.modules import 补传半截收口 as 同收口

默认容量 = 8


class 边缓异常(Exception):
    pass


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 新号(前缀: str) -> str:
    return f"{前缀}-{uuid.uuid4().hex[:10]}"


def 摘要(文本: str) -> str:
    return hashlib.sha256(文本.encode("utf-8")).hexdigest()[:16]


def 初始化(c) -> None:
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 边节点 (
  节点号 TEXT PRIMARY KEY,
  名 TEXT NOT NULL,
  态 TEXT NOT NULL DEFAULT '在线',
  入册时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 缓环仓 (
  环号 TEXT PRIMARY KEY,
  节点号 TEXT NOT NULL,
  容量 INTEGER NOT NULL,
  已用 INTEGER NOT NULL DEFAULT 0,
  头序 INTEGER NOT NULL DEFAULT 0,
  尾序 INTEGER NOT NULL DEFAULT 0,
  建时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 入帧簿 (
  帧号 TEXT PRIMARY KEY,
  节点号 TEXT NOT NULL,
  环号 TEXT NOT NULL,
  序 INTEGER NOT NULL,
  载荷摘要 TEXT NOT NULL,
  态 TEXT NOT NULL DEFAULT '在环',
  入时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 水位钉 (
  环号 TEXT PRIMARY KEY,
  已确认序 INTEGER NOT NULL DEFAULT 0,
  悬空序 INTEGER NOT NULL DEFAULT 0,
  钉时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 溢弃策 (
  环号 TEXT PRIMARY KEY,
  策略 TEXT NOT NULL DEFAULT '拒新',
  改时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 溢弃账 (
  账号 TEXT PRIMARY KEY,
  环号 TEXT NOT NULL,
  帧号 TEXT NOT NULL,
  因 TEXT NOT NULL,
  记时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 补传轨 (
  窗号 TEXT PRIMARY KEY,
  环号 TEXT NOT NULL,
  起序 INTEGER NOT NULL,
  止序 INTEGER NOT NULL,
  态 TEXT NOT NULL DEFAULT '开',
  开时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 云落册 (
  落号 TEXT PRIMARY KEY,
  帧号 TEXT NOT NULL,
  环号 TEXT NOT NULL,
  序 INTEGER NOT NULL,
  云摘要 TEXT NOT NULL,
  落时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  说明 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL DEFAULT '空'
);
"""
    )
    # 14-replay-half-seal：同票表、双端票号列与互斥索引（幂等迁移）。
    迁移同票(c)


def 清场归零(c) -> dict:
    初始化(c)
    for t in (
        "云落册",
        "补传同票",
        "补传轨",
        "溢弃账",
        "溢弃策",
        "水位钉",
        "入帧簿",
        "缓环仓",
        "边节点",
    ):
        c.execute(f"DELETE FROM {t}")
    ts = 现在()
    c.execute(
        "INSERT INTO 边节点(节点号,名,态,入册时) VALUES(?,?,?,?)",
        ("节甲", "边缘柜甲", "在线", ts),
    )
    c.execute(
        "INSERT INTO 边节点(节点号,名,态,入册时) VALUES(?,?,?,?)",
        ("节乙", "边缘柜乙", "离线", ts),
    )
    环号 = "环-节甲"
    c.execute(
        "INSERT INTO 缓环仓(环号,节点号,容量,已用,头序,尾序,建时) VALUES(?,?,?,?,?,?,?)",
        (环号, "节甲", 默认容量, 0, 0, 0, ts),
    )
    c.execute(
        "INSERT INTO 水位钉(环号,已确认序,悬空序,钉时) VALUES(?,?,?,?)",
        (环号, 0, 0, ts),
    )
    c.execute(
        "INSERT INTO 溢弃策(环号,策略,改时) VALUES(?,?,?)",
        (环号, "拒新", ts),
    )
    c.commit()
    return 情览(c)


def 情览(c) -> dict:
    环 = c.execute("SELECT * FROM 缓环仓 WHERE 环号='环-节甲'").fetchone()
    水 = c.execute("SELECT * FROM 水位钉 WHERE 环号='环-节甲'").fetchone()
    return {
        "节点数": c.execute("SELECT COUNT(*) FROM 边节点").fetchone()[0],
        "在线数": c.execute("SELECT COUNT(*) FROM 边节点 WHERE 态='在线'").fetchone()[0],
        "环已用": 环["已用"] if 环 else 0,
        "环容量": 环["容量"] if 环 else 0,
        "已确认序": 水["已确认序"] if 水 else 0,
        "悬空序": 水["悬空序"] if 水 else 0,
        "在环帧": c.execute("SELECT COUNT(*) FROM 入帧簿 WHERE 态='在环'").fetchone()[0],
        "溢弃行": c.execute("SELECT COUNT(*) FROM 溢弃账").fetchone()[0],
        "补传窗": c.execute("SELECT COUNT(*) FROM 补传轨 WHERE 态='开'").fetchone()[0],
        "云落行": c.execute("SELECT COUNT(*) FROM 云落册").fetchone()[0],
    }


def _环(c, 环号: str = "环-节甲"):
    环 = c.execute("SELECT * FROM 缓环仓 WHERE 环号=?", (环号,)).fetchone()
    if not 环:
        raise 边缓异常("缓环不存在")
    return 环


def 灌一撮帧(c, 条数: int = 3, 环号: str = "环-节甲") -> dict:
    环 = _环(c, 环号)
    节 = c.execute("SELECT * FROM 边节点 WHERE 节点号=?", (环["节点号"],)).fetchone()
    if not 节 or 节["态"] != "在线":
        raise 边缓异常("离线拒入帧")
    策 = c.execute("SELECT * FROM 溢弃策 WHERE 环号=?", (环号,)).fetchone()
    策略 = 策["策略"] if 策 else "拒新"
    写入 = []
    for i in range(max(1, min(条数, 16))):
        环 = _环(c, 环号)
        if 环["已用"] >= 环["容量"]:
            if 策略 == "拒新":
                raise 边缓异常("满环拒新闸")
            # 丢旧：丢掉头序最早在环帧
            旧 = c.execute(
                "SELECT * FROM 入帧簿 WHERE 环号=? AND 态='在环' ORDER BY 序 ASC LIMIT 1",
                (环号,),
            ).fetchone()
            if not 旧:
                raise 边缓异常("满环无旧可丢")
            c.execute("UPDATE 入帧簿 SET 态='溢弃' WHERE 帧号=?", (旧["帧号"],))
            账号 = 新号("溢")
            c.execute(
                "INSERT INTO 溢弃账(账号,环号,帧号,因,记时) VALUES(?,?,?,?,?)",
                (账号, 环号, 旧["帧号"], "丢旧腾位", 现在()),
            )
            新头 = 环["头序"] + 1
            c.execute(
                "UPDATE 缓环仓 SET 已用=已用-1, 头序=? WHERE 环号=?",
                (新头, 环号),
            )
            环 = _环(c, 环号)
        序 = 环["尾序"] + 1
        帧号 = 新号("帧")
        载荷 = f"{环['节点号']}:{序}:{uuid.uuid4().hex[:8]}"
        ts = 现在()
        c.execute(
            "INSERT INTO 入帧簿(帧号,节点号,环号,序,载荷摘要,态,入时) VALUES(?,?,?,?,?,?,?)",
            (帧号, 环["节点号"], 环号, 序, 摘要(载荷), "在环", ts),
        )
        c.execute(
            "UPDATE 缓环仓 SET 已用=已用+1, 尾序=? WHERE 环号=?",
            (序, 环号),
        )
        c.execute(
            "UPDATE 水位钉 SET 悬空序=?, 钉时=? WHERE 环号=?",
            (序, ts, 环号),
        )
        写入.append({"帧号": 帧号, "序": 序})
    c.commit()
    return {"写入": 写入, "情览": 情览(c)}


def 钉确认水位(c, 环号: str = "环-节甲", 到序: int | None = None) -> dict:
    环 = _环(c, 环号)
    水 = c.execute("SELECT * FROM 水位钉 WHERE 环号=?", (环号,)).fetchone()
    if not 水:
        raise 边缓异常("无水位钉")
    if 到序 is None:
        到序 = 环["尾序"]
    if 到序 < 水["已确认序"]:
        raise 边缓异常("水位不可回退")
    if 到序 > 环["尾序"]:
        raise 边缓异常("确认序超过尾序")
    c.execute(
        "UPDATE 水位钉 SET 已确认序=?, 钉时=? WHERE 环号=?",
        (到序, 现在(), 环号),
    )
    c.commit()
    return {"已确认序": 到序, "情览": 情览(c)}


def 改溢策(c, 策略: str, 环号: str = "环-节甲") -> dict:
    if 策略 not in ("拒新", "丢旧"):
        raise 边缓异常("未知溢策")
    _环(c, 环号)
    c.execute(
        "INSERT INTO 溢弃策(环号,策略,改时) VALUES(?,?,?) "
        "ON CONFLICT(环号) DO UPDATE SET 策略=excluded.策略, 改时=excluded.改时",
        (环号, 策略, 现在()),
    )
    c.commit()
    return {"策略": 策略, "情览": 情览(c)}


def 压满溢弃(c, 环号: str = "环-节甲") -> dict:
    环 = _环(c, 环号)
    策 = c.execute("SELECT * FROM 溢弃策 WHERE 环号=?", (环号,)).fetchone()
    策略 = 策["策略"] if 策 else "拒新"
    目标 = 环["容量"] + 1
    还需 = max(0, 目标 - 环["已用"])
    if 还需 == 0:
        还需 = 1
    if 策略 == "拒新" and 环["已用"] >= 环["容量"]:
        # 刻意再灌一条以触发拒
        try:
            return 灌一撮帧(c, 1, 环号)
        except 边缓异常 as e:
            return {"ok": False, "错码": str(e), "情览": 情览(c)}
    return 灌一撮帧(c, 还需, 环号)


def 开补传窗(c, 环号: str = "环-节甲", 开窗键: str = "") -> dict:
    """开补传窗 + 立同票；开窗键独立幂等，连点不冒充冲补。"""
    return 同收口.开补传窗(c, 环号, 开窗键)


def 冲补一截(c, 窗号: str = "", 环号: str = "环-节甲", 冲补键: str = "") -> dict:
    """同窗同票收口：轨侧权威，云落按票派生，单事务封齐。"""
    return 同收口.同窗冲补(c, 窗号, 环号, 冲补键)


def 注入半截(c, 形态: str, 窗号: str = "", 环号: str = "环-节甲") -> dict:
    """料袋对撞：确定性注入「开窗成云空 / 云成窗开」半截残态。"""
    return 同收口.注入半截残态(c, 形态, 窗号, 环号)


def 半截拉起(c, 环号: str = "环-节甲") -> dict:
    """半截拉起：核红并按票补偿回执行前水位（不造假绿/假云落）。"""
    return 同收口.拉起半截(c, 环号)


def 同票核证(c, 环号: str = "环-节甲") -> dict:
    """同票核证；有交错残态时抛边缓异常(补传冲交错)。"""
    return 同收口.同票核证(c, 环号)


def 同窗态势(c, 环号: str = "环-节甲") -> dict:
    """窗徽与云落行数同源快照，供页上徽标同批刷新。"""
    return 同收口.同窗态势(c, 环号)


def 半截清缓(c, 环号: str = "环-节甲") -> dict:
    """故意半截：清在环帧后不改水位，便于邻题补回滚。底座给出可观测半截态。"""
    环 = _环(c, 环号)
    水前 = c.execute("SELECT * FROM 水位钉 WHERE 环号=?", (环号,)).fetchone()
    c.execute("UPDATE 入帧簿 SET 态='清残' WHERE 环号=? AND 态='在环'", (环号,))
    c.execute("UPDATE 缓环仓 SET 已用=0 WHERE 环号=?", (环号,))
    # 故意不改水位钉 → 半截
    c.commit()
    return {
        "半截": True,
        "环已用": 0,
        "水位仍确认": 水前["已确认序"] if 水前 else 0,
        "情览": 情览(c),
    }


def 缓核对(c, 环号: str = "环-节甲") -> dict:
    环 = _环(c, 环号)
    水 = c.execute("SELECT * FROM 水位钉 WHERE 环号=?", (环号,)).fetchone()
    在环 = c.execute(
        "SELECT COUNT(*) FROM 入帧簿 WHERE 环号=? AND 态='在环'", (环号,)
    ).fetchone()[0]
    云落 = c.execute(
        "SELECT COUNT(*) FROM 云落册 WHERE 环号=?", (环号,)
    ).fetchone()[0]
    位通 = 环["已用"] == 在环
    水通 = 水 is not None and 水["已确认序"] <= 环["尾序"]
    云通 = 云落 >= 0
    半截脏 = (
        在环 == 0
        and 水 is not None
        and 水["已确认序"] > 0
        and 环["已用"] == 0
        and c.execute(
            "SELECT COUNT(*) FROM 入帧簿 WHERE 环号=? AND 态='清残'", (环号,)
        ).fetchone()[0]
        > 0
        and c.execute(
            "SELECT COUNT(*) FROM 云落册 WHERE 环号=?", (环号,)
        ).fetchone()[0]
        == 0
    )
    # 同票核：窗号 / 窗态 / 云落有无 / 水位漂移同窗对照。
    同票核 = 扫描同票(c, 环号)
    哈希 = 对拍云落(c, 环号)
    同票通 = 同票核["核对位"] == "通过"
    哈希通 = 哈希["哈希一致"]
    ok = 位通 and 水通 and 云通 and not 半截脏 and 同票通 and 哈希通
    return {
        "核对位": "通过" if ok else "未过",
        "环占用对齐": 位通,
        "水位未越尾": 水通,
        "半截脏": 半截脏,
        "云落行": 云落,
        "错码": 同票核["错码"],
        "交错形态": 同票核["交错形态"],
        "窗徽": 同票核["窗徽"],
        "同票明细": 同票核["明细"],
        "哈希一致": 哈希通,
        "哈希不符": 哈希["不符行数"],
        "情览": 情览(c),
    }


def 列表(c, 表: str) -> list[dict]:
    允许 = {
        "边节点",
        "入帧簿",
        "缓环仓",
        "水位钉",
        "溢弃策",
        "溢弃账",
        "补传轨",
        "补传同票",
        "云落册",
        "空桩",
    }
    if 表 not in 允许:
        raise 边缓异常("未知表")
    rows = c.execute(f"SELECT * FROM {表}").fetchall()
    return [dict(r) for r in rows]
