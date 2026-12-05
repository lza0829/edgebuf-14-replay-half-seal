"""空桩实装：补传半截收口（本题主模块）。

把「开补传窗」与「冲补一截」收进**同一张票**，并落实题面的收口铁律：

1. 开窗键与冲补键拆开、各自幂等，却可指向同一窗号（同票）；
2. 同窗收口权威只留一条——本模块采用「跟补传轨侧收口」：
   窗票在一个事务里把云落派生行、水位、环占用、窗态、票态一次封齐；
   云落册只是按票派生的旁听账，不反向回写窗；
3. 交错失败必须闭：任何一步失败整体回滚，不留「窗收云空 / 云成窗开」；
4. 料袋 replay_half_torn 的两种残态由 :func:`注入半截残态` 确定性造出
   （模拟旧底座非原子交错的偶发半截），:func:`拉起半截` 核红后按票
   补偿回执行前水位，两端旧名留废、禁止复用，再走一次正规同票收口即绿。
"""
from __future__ import annotations

import json
import sqlite3

from app.modules.补传同票核 import (
    错码_补传冲交错 as 错码,
    形态_窗收云空,
    形态_云成窗开,
    票态_执行中,
    票态_同收,
    票态_半,
    票态_回前,
    窗态_开,
    窗态_收,
    窗态_废,
    权威_补传轨,
    扫描同票,
    迁移同票,
)
from app.modules.补传幂等键 import 规范键, 查开窗票, 查冲补票
from app.modules.半截清缓回滚 import 回滚清残帧
from app.modules.云落哈希对拍 import 对拍云落


def _栈():
    # 延迟导入：边缓栈顶层会导入本模块，避免循环导入。
    from app.modules import 边缓栈
    return 边缓栈


def _段帧(c, 窗) -> list:
    """取窗段内当前在环帧，按序；优先用开票时快照的段帧清单。"""
    票 = c.execute(
        "SELECT * FROM 补传同票 WHERE 窗号=?", (窗["窗号"],)
    ).fetchone()
    清单 = []
    if 票 is not None:
        try:
            清单 = json.loads(票["段帧"] or "[]")
        except json.JSONDecodeError:
            清单 = []
    if 清单:
        帧们 = c.execute(
            f"SELECT * FROM 入帧簿 WHERE 帧号 IN ({','.join('?' * len(清单))}) "
            "ORDER BY 序",
            清单,
        ).fetchall()
        if 帧们:
            return list(帧们)
    return list(
        c.execute(
            "SELECT * FROM 入帧簿 WHERE 环号=? AND 态='在环' "
            "AND 序>=? AND 序<=? ORDER BY 序",
            (窗["环号"], 窗["起序"], 窗["止序"]),
        ).fetchall()
    )


def _建票(c, 窗, 水位前: int, 开窗键: str) -> dict:
    栈 = _栈()
    票号 = 栈.新号("票")
    ts = 栈.现在()
    帧们 = c.execute(
        "SELECT 帧号 FROM 入帧簿 WHERE 环号=? AND 态='在环' "
        "AND 序>=? AND 序<=? ORDER BY 序",
        (窗["环号"], 窗["起序"], 窗["止序"]),
    ).fetchall()
    段帧 = [r["帧号"] for r in 帧们]
    c.execute(
        """
        INSERT INTO 补传同票(票号,窗号,环号,开窗键,冲补键,起序,止序,水位前,
                              段帧,落号清单,云落数,权威,态,残态,错码,建时,收时,回时)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            票号, 窗["窗号"], 窗["环号"], 规范键(开窗键), "",
            窗["起序"], 窗["止序"], int(水位前),
            json.dumps(段帧, ensure_ascii=False), "[]", 0, "",
            票态_执行中, "", "", ts, "", "",
        ),
    )
    c.execute("UPDATE 补传轨 SET 票号=? WHERE 窗号=?", (票号, 窗["窗号"]))
    return {"票号": 票号, "段帧": 段帧}


def _开窗回执(栈, c, 旧窗, 旧票, 键: str, 重放: bool) -> dict:
    return {
        "窗号": 旧窗["窗号"],
        "票号": 旧票["票号"] if 旧票 is not None else (旧窗["票号"] or ""),
        "起序": 旧窗["起序"],
        "止序": 旧窗["止序"],
        "开窗键": 键,
        "幂等重放": bool(重放),
        "情览": 栈.情览(c),
    }


def 开补传窗(c, 环号: str = "环-节甲", 开窗键: str = "") -> dict:
    """开补传窗并立同票。

    并发安全要点：水位/尾序/在开窗的**重读与插入放进同一个
    ``BEGIN IMMEDIATE`` 临界区**。旧实现只在函数入口读一次水位，
    校验与插入之间若被调度拖出一个完整的「邻窗开→冲补收」周期，
    迟到的开窗会按旧段 [起,止] 插出第二张窗（部分唯一索引只在
    插入瞬间兜底，挡不住「前窗已收后才插入」的陈旧校验）。
    立即事务持写锁串行化所有开窗者：锁内重读必见最新水位与窗态，
    段已被推进或已有开窗口时当场失败闭，绝不产生重叠段空票。
    """
    栈 = _栈()
    迁移同票(c)
    键 = 规范键(开窗键)

    # 快速幂等路径：同开窗键已落账（连点同一个开窗键）直接回原窗票，
    # 不抢写锁。并发同键的极端情况由临界区内的锁内复查兜底。
    if 键:
        旧票 = 查开窗票(c, 环号, 键)
        if 旧票 is not None:
            if 旧票["态"] in (票态_回前, 票态_半):
                # 半截残态/回前票的开窗键属两端相关名，禁止复用冒充新窗。
                raise 栈.边缓异常("半截票相关名禁止复用")
            旧窗 = c.execute(
                "SELECT * FROM 补传轨 WHERE 窗号=?", (旧票["窗号"],)
            ).fetchone()
            c.commit()
            return _开窗回执(栈, c, 旧窗, 旧票, 键, True)

    # 临界区：显式立即事务，把校验与插入原子化。
    if c.in_transaction:
        # 调用方连接上若残留隐式事务（本函数正常路径不会），先收尾。
        c.commit()
    c.execute("BEGIN IMMEDIATE")
    try:
        水 = c.execute("SELECT * FROM 水位钉 WHERE 环号=?", (环号,)).fetchone()
        if not 水:
            c.rollback()
            raise 栈.边缓异常("无水位钉")
        环 = 栈._环(c, 环号)
        起 = 水["已确认序"] + 1
        止 = 环["尾序"]
        if 起 > 止:
            c.rollback()
            raise 栈.边缓异常("无可补传段")

        # 锁内复查开窗键：并发同键连点时，后到者必见先到者已提交的票，
        # 走幂等重放而不是撞唯一索引。
        if 键:
            旧票 = 查开窗票(c, 环号, 键)
            if 旧票 is not None:
                if 旧票["态"] in (票态_回前, 票态_半):
                    c.rollback()
                    raise 栈.边缓异常("半截票相关名禁止复用")
                旧窗 = c.execute(
                    "SELECT * FROM 补传轨 WHERE 窗号=?", (旧票["窗号"],)
                ).fetchone()
                c.commit()
                return _开窗回执(栈, c, 旧窗, 旧票, 键, True)

        开 = c.execute(
            "SELECT * FROM 补传轨 WHERE 环号=? AND 态='开' ORDER BY rowid DESC LIMIT 1",
            (环号,),
        ).fetchone()
        if 开 is not None:
            c.rollback()
            raise 栈.边缓异常("已有开窗")

        窗号 = 栈.新号("窗")
        ts = 栈.现在()
        c.execute(
            "INSERT INTO 补传轨(窗号,环号,起序,止序,态,开时,票号,权威,错码,封时) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (窗号, 环号, 起, 止, 窗态_开, ts, "", "", "", ""),
        )
        窗行 = c.execute(
            "SELECT * FROM 补传轨 WHERE 窗号=?", (窗号,)
        ).fetchone()
        票 = _建票(c, 窗行, 水["已确认序"], 键)
        c.commit()
    except sqlite3.IntegrityError as e:
        c.rollback()
        # 唯一索引（环内开窗口 / 开窗键）是最后一道兜底：竞争失败即失败闭，
        # 绝不留半窗。
        raise 栈.边缓异常("已有开窗") from e
    except 栈.边缓异常:
        raise
    except Exception:
        c.rollback()
        raise

    return {
        "窗号": 窗号,
        "票号": 票["票号"],
        "起序": 起,
        "止序": 止,
        "开窗键": 键,
        "幂等重放": False,
        "情览": 栈.情览(c),
    }


def _回执(c, 窗, 票, 落数: int, 重放: bool, 冲补键: str) -> dict:
    栈 = _栈()
    return {
        "窗号": 窗["窗号"],
        "票号": 票["票号"] if 票 is not None else (窗["票号"] or ""),
        "落数": 落数,
        "同窗收口": True,
        "权威": 权威_补传轨,
        "幂等重放": bool(重放),
        "冲补键": 规范键(冲补键),
        "情览": 栈.情览(c),
    }


def 同窗冲补(c, 窗号: str = "", 环号: str = "环-节甲", 冲补键: str = "") -> dict:
    """同票权威收口：云落派生 + 水位/环占用 + 窗票同封，单事务。"""
    栈 = _栈()
    迁移同票(c)
    键 = 规范键(冲补键)

    if 键:
        旧票 = 查冲补票(c, 环号, 键)
        if 旧票 is not None and 旧票["态"] == 票态_同收:
            旧窗 = c.execute(
                "SELECT * FROM 补传轨 WHERE 窗号=?", (旧票["窗号"],)
            ).fetchone()
            c.commit()
            return _回执(c, 旧窗, 旧票, 旧票["云落数"], True, 键)

    if 窗号:
        窗 = c.execute("SELECT * FROM 补传轨 WHERE 窗号=?", (窗号,)).fetchone()
    else:
        # 环内至多一张「开」窗（部分唯一索引）；rowid 兜底取最近插入。
        窗 = c.execute(
            "SELECT * FROM 补传轨 WHERE 环号=? AND 态='开' ORDER BY rowid DESC LIMIT 1",
            (环号,),
        ).fetchone()
    if 窗 is None:
        raise 栈.边缓异常("无开窗")
    if 窗["态"] != 窗态_开:
        raise 栈.边缓异常("窗已收")

    票 = c.execute("SELECT * FROM 补传同票 WHERE 窗号=?", (窗["窗号"],)).fetchone()
    if 票 is None:
        水 = c.execute("SELECT * FROM 水位钉 WHERE 环号=?", (窗["环号"],)).fetchone()
        票info = _建票(c, 窗, 水["已确认序"] if 水 else 0, "")
        票 = c.execute("SELECT * FROM 补传同票 WHERE 票号=?", (票info["票号"],)).fetchone()
    if 票["态"] == 票态_半 or 票["态"] == 票态_回前:
        # 残态必须先「半截拉起」回前，禁止在半票上直接假收口。
        raise 栈.边缓异常(错码)

    帧们 = _段帧(c, 窗)
    ts = 栈.现在()
    落号清单 = []
    try:
        for f in 帧们:
            已 = c.execute(
                "SELECT 1 FROM 云落册 WHERE 帧号=?", (f["帧号"],)
            ).fetchone()
            if 已 is not None:
                continue
            落号 = 栈.新号("落")
            c.execute(
                "INSERT INTO 云落册(落号,帧号,环号,序,云摘要,落时,票号) "
                "VALUES(?,?,?,?,?,?,?)",
                (落号, f["帧号"], f["环号"], f["序"], f["载荷摘要"], ts, 票["票号"]),
            )
            c.execute(
                "UPDATE 入帧簿 SET 态='已落' WHERE 帧号=?", (f["帧号"],)
            )
            落号清单.append(落号)

        # 铁律：冲补若发生就必须派生云落行。若本票一行云落都没有
        # （典型：迟到开窗按旧段开票，段帧已被邻票云落），绝不允许
        # 把空票封成「同收」——整体回滚并按固定错码失败闭。
        本票云数 = c.execute(
            "SELECT COUNT(*) FROM 云落册 WHERE 票号=?", (票["票号"],)
        ).fetchone()[0]
        if 本票云数 == 0:
            c.rollback()
            raise 栈.边缓异常(错码)

        if 帧们:
            最大 = max(f["序"] for f in 帧们)
            c.execute(
                "UPDATE 水位钉 SET 已确认序=?, 钉时=? WHERE 环号=?",
                (最大, ts, 窗["环号"]),
            )
        已用 = c.execute(
            "SELECT COUNT(*) FROM 入帧簿 WHERE 环号=? AND 态='在环'",
            (窗["环号"],),
        ).fetchone()[0]
        c.execute("UPDATE 缓环仓 SET 已用=? WHERE 环号=?", (已用, 窗["环号"]))

        云落数 = c.execute(
            "SELECT COUNT(*) FROM 云落册 WHERE 票号=?", (票["票号"],)
        ).fetchone()[0]
        cur = c.execute(
            """
            UPDATE 补传同票
               SET 冲补键=?, 态=?, 权威=?, 云落数=?, 落号清单=?, 收时=?
             WHERE 票号=? AND 态=?
            """,
            (
                键, 票态_同收, 权威_补传轨, 云落数,
                json.dumps(落号清单 or json.loads(票["落号清单"] or "[]"),
                           ensure_ascii=False),
                ts, 票["票号"], 票态_执行中,
            ),
        )
        if cur.rowcount != 1:
            c.rollback()
            raise 栈.边缓异常("同票收口竞争失败")
        c.execute(
            "UPDATE 补传轨 SET 态=?, 权威=?, 错码='', 封时=? WHERE 窗号=?",
            (窗态_收, 权威_补传轨, ts, 窗["窗号"]),
        )
        c.commit()
    except sqlite3.IntegrityError as e:
        c.rollback()
        msg = str(e)
        if "冲补键" in msg or "idx_同票_冲补键" in msg:
            raise 栈.边缓异常("冲补键已使用") from e
        raise 栈.边缓异常("同票收口冲突") from e

    票后 = c.execute("SELECT * FROM 补传同票 WHERE 票号=?", (票["票号"],)).fetchone()
    窗后 = c.execute("SELECT * FROM 补传轨 WHERE 窗号=?", (窗["窗号"],)).fetchone()
    return _回执(c, 窗后, 票后, len(落号清单), False, 键)


def 注入半截残态(c, 形态: str, 窗号: str = "", 环号: str = "环-节甲") -> dict:
    """料袋对撞用：确定性造出旧底座交错的两种半截残态（不做收口）。"""
    栈 = _栈()
    迁移同票(c)
    if 形态 not in (形态_窗收云空, 形态_云成窗开):
        raise 栈.边缓异常(f"未知半截形态:{形态}")

    if 窗号:
        窗 = c.execute("SELECT * FROM 补传轨 WHERE 窗号=?", (窗号,)).fetchone()
    else:
        # 多窗相邻同秒开票时，开时只有秒级精度，rowid 才是插入先后的权威。
        窗 = c.execute(
            "SELECT * FROM 补传轨 WHERE 环号=? ORDER BY rowid DESC LIMIT 1",
            (环号,),
        ).fetchone()
    if 窗 is None:
        raise 栈.边缓异常("无窗可注入半截")
    票 = c.execute("SELECT * FROM 补传同票 WHERE 窗号=?", (窗["窗号"],)).fetchone()
    if 票 is None:
        水 = c.execute("SELECT * FROM 水位钉 WHERE 环号=?", (窗["环号"],)).fetchone()
        info = _建票(c, 窗, 水["已确认序"] if 水 else 0, "")
        票 = c.execute("SELECT * FROM 补传同票 WHERE 票号=?", (info["票号"],)).fetchone()

    ts = 栈.现在()
    if 形态 == 形态_窗收云空:
        # 轨侧提交胜出：窗已收；云侧一行未派生；水位停在执行前 → 互斥漂。
        c.execute(
            "UPDATE 补传轨 SET 态=?, 封时=?, 错码=? WHERE 窗号=?",
            (窗态_收, ts, 错码, 窗["窗号"]),
        )
        c.execute(
            "UPDATE 补传同票 SET 态=?, 残态=?, 错码=?, 权威='', 收时='' WHERE 票号=?",
            (票态_半, 形态_窗收云空, 错码, 票["票号"]),
        )
        落数 = 0
    else:
        # 云侧提交胜出：云落已落、水位已进；轨侧窗仍开、票未封。
        帧们 = _段帧(c, 窗)
        落号清单 = []
        for f in 帧们:
            if c.execute("SELECT 1 FROM 云落册 WHERE 帧号=?", (f["帧号"],)).fetchone():
                continue
            落号 = 栈.新号("落")
            c.execute(
                "INSERT INTO 云落册(落号,帧号,环号,序,云摘要,落时,票号) "
                "VALUES(?,?,?,?,?,?,?)",
                (落号, f["帧号"], f["环号"], f["序"], f["载荷摘要"], ts, 票["票号"]),
            )
            c.execute(
                "UPDATE 入帧簿 SET 态='已落' WHERE 帧号=?", (f["帧号"],)
            )
            落号清单.append(落号)
        if 帧们:
            c.execute(
                "UPDATE 水位钉 SET 已确认序=?, 钉时=? WHERE 环号=?",
                (max(f["序"] for f in 帧们), ts, 窗["环号"]),
            )
        已用 = c.execute(
            "SELECT COUNT(*) FROM 入帧簿 WHERE 环号=? AND 态='在环'",
            (窗["环号"],),
        ).fetchone()[0]
        c.execute("UPDATE 缓环仓 SET 已用=? WHERE 环号=?", (已用, 窗["环号"]))
        c.execute(
            "UPDATE 补传同票 SET 态=?, 残态=?, 错码=?, 权威='', 云落数=?, "
            "落号清单=? WHERE 票号=?",
            (票态_半, 形态_云成窗开, 错码, len(落号清单),
             json.dumps(落号清单, ensure_ascii=False), 票["票号"]),
        )
        落数 = len(落号清单)

    c.commit()
    return {
        "注入": True,
        "形态": 形态,
        "错码": 错码,
        "窗号": 窗["窗号"],
        "票号": 票["票号"],
        "落数": 落数,
        "情览": _栈().情览(c),
    }


def 拉起半截(c, 环号: str = "环-节甲") -> dict:
    """半截拉起：核红 → 按票补偿回执行前 → 留废名 → 再核至绿。

    注意：本函数**不**把残态假收成绿；它只做回前补偿。调用方随后走一次
    正规 ``开补传窗 + 同窗冲补`` 才得到同窗收口绿。
    """
    栈 = _栈()
    迁移同票(c)
    核前 = 扫描同票(c, 环号)
    回前 = []
    for 项 in 核前["明细"]:
        票号 = 项["票号"]
        票 = c.execute("SELECT * FROM 补传同票 WHERE 票号=?", (票号,)).fetchone() if 票号 else None
        窗号 = 项["窗号"]
        if 票 is not None:
            云行 = c.execute(
                "SELECT 落号, 帧号 FROM 云落册 WHERE 票号=?", (票["票号"],)
            ).fetchall()
            撤云落 = [r["落号"] for r in 云行]
            复帧 = []
            for r in 云行:
                c.execute(
                    "UPDATE 入帧簿 SET 态='在环' WHERE 帧号=? AND 态='已落'",
                    (r["帧号"],),
                )
                复帧.append(r["帧号"])
            c.execute("DELETE FROM 云落册 WHERE 票号=?", (票["票号"],))
            c.execute(
                "UPDATE 水位钉 SET 已确认序=?, 钉时=? WHERE 环号=?",
                (票["水位前"], 栈.现在(), 环号),
            )
            已用 = c.execute(
                "SELECT COUNT(*) FROM 入帧簿 WHERE 环号=? AND 态='在环'",
                (环号,),
            ).fetchone()[0]
            c.execute("UPDATE 缓环仓 SET 已用=? WHERE 环号=?", (已用, 环号))
            c.execute(
                "UPDATE 补传同票 SET 态=?, 错码=?, 权威='', 回时=? WHERE 票号=?",
                (票态_回前, 错码, 栈.现在(), 票["票号"]),
            )
        else:
            撤云落 = []
            复帧 = []
        # 窗端留废：窗号/票号/落号全部保留在账，任何新票不得复用。
        c.execute(
            "UPDATE 补传轨 SET 态=?, 错码=? WHERE 窗号=?",
            (窗态_废, 错码, 窗号),
        )
        回前.append(
            {
                "形态": 项["形态"],
                "错码": 错码,
                "窗号": 窗号,
                "票号": 票号,
                "撤云落行": 撤云落,
                "复帧": 复帧,
                "水位回到": 票["水位前"] if 票 is not None else 0,
            }
        )

    清缓 = 回滚清残帧(c, 环号)
    c.commit()

    核后 = 扫描同票(c, 环号)
    哈希 = 对拍云落(c, 环号)
    总核 = 栈.缓核对(c, 环号)
    return {
        "拉起": True,
        "红": bool(回前),
        "错码": 错码 if 回前 else "",
        "回前": 回前,
        "清缓回滚": 清缓,
        "同票核": 核后,
        "哈希对拍": 哈希,
        "核对位": 总核["核对位"],
        "缓核对": 总核,
        "情览": 栈.情览(c),
    }


def 同票核证(c, 环号: str = "环-节甲") -> dict:
    """核证入口：有红直接抛固定错码（经路由变 400 detail）。"""
    核 = 扫描同票(c, 环号)
    if 核["核对位"] == "未过":
        raise _栈().边缓异常(核["错码"] or 错码)
    return 核


def 同窗态势(c, 环号: str = "环-节甲") -> dict:
    """页上窗徽与云落行数同源快照（同一连接同一批读）。"""
    栈 = _栈()
    核 = 扫描同票(c, 环号)
    return {
        "窗徽": 核["窗徽"],
        "云落行": 核["云落行"],
        "核对位": 核["核对位"],
        "错码": 核["错码"],
        "交错形态": 核["交错形态"],
        "明细": 核["明细"],
        "哈希对拍": 对拍云落(c, 环号),
        "情览": 栈.情览(c),
    }
