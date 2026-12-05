"""空桩实装：补传幂等键。

开窗键与冲补键**拆开**：

- ``开窗键`` 只标识一次「开补传窗」提交，连点开窗且键相同 → 幂等返回
  同一张窗票，绝不触发冲补、绝不落云行；
- ``冲补键`` 只标识一次「冲补一截」提交，同键重放 → 返回同一次收口回执，
  不重复落云；
- 两键落在 ``补传同票`` 的不同列与不同部分唯一索引上，可指向同一窗号，
  但互不冒充（拿开窗键去冲补、或拿冲补键去开窗都走各自的查表）。

半截回前票上用过的键视为「两端相关名」，禁止在补开时复用。
"""
from __future__ import annotations

开窗键 = "开窗键"
冲补键 = "冲补键"


def 规范键(v) -> str:
    return str(v or "").strip()


def 查开窗票(c, 环号: str, 键: str):
    键 = 规范键(键)
    if not 键:
        return None
    return c.execute(
        "SELECT * FROM 补传同票 WHERE 环号=? AND 开窗键=?",
        (环号, 键),
    ).fetchone()


def 查冲补票(c, 环号: str, 键: str):
    键 = 规范键(键)
    if not 键:
        return None
    return c.execute(
        "SELECT * FROM 补传同票 WHERE 环号=? AND 冲补键=?",
        (环号, 键),
    ).fetchone()


def 键名不混(开窗键值: str, 冲补键值: str) -> bool:
    """两个键即便取值相同也分属两列；这里仅用于显式对照断言。"""
    return 规范键(开窗键值) != 规范键(冲补键值) or (
        规范键(开窗键值) == "" and 规范键(冲补键值) == ""
    )
