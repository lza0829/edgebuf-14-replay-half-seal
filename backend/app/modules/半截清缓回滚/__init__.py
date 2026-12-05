"""空桩实装：半截清缓回滚。

底座 ``/api/半截清缓`` 会把在环帧一律打成 ``清残``、环占用归零，却故意
不动水位钉，制造可观测半截态。本模块负责把这一端补偿回执行前：

- ``清残`` 帧恢复为 ``在环``（帧号/序/载荷不动，名称不换新）；
- 缓环仓 ``已用`` 按真实在环计数重算；
- 水位钉本就未被半截清缓修改，无需回写。

同票交错残态（窗收云空 / 云成窗开）的补偿在
:mod:`app.modules.补传半截收口` 中按票执行，两端名称一律留废不复用。
"""
from __future__ import annotations


def 回滚清残帧(c, 环号: str = "环-节甲") -> dict:
    残帧 = c.execute(
        "SELECT 帧号 FROM 入帧簿 WHERE 环号=? AND 态='清残' ORDER BY 序",
        (环号,),
    ).fetchall()
    复帧数 = len(残帧)
    c.execute(
        "UPDATE 入帧簿 SET 态='在环' WHERE 环号=? AND 态='清残'",
        (环号,),
    )
    已用 = c.execute(
        "SELECT COUNT(*) FROM 入帧簿 WHERE 环号=? AND 态='在环'",
        (环号,),
    ).fetchone()[0]
    c.execute(
        "UPDATE 缓环仓 SET 已用=? WHERE 环号=?",
        (已用, 环号),
    )
    return {
        "清残帧": [r["帧号"] for r in 残帧],
        "复帧": 复帧数,
        "环已用": 已用,
    }
