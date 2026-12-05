"""空桩实装：云落哈希对拍。

云落册行的 ``云摘要`` 必须与入帧簿 ``载荷摘要`` 同源一致；同票收口时
云行由窗票段帧派生，摘要是逐帧拷贝，对拍用来防「假云落」。
"""
from __future__ import annotations


def 对拍云落(c, 环号: str = "环-节甲") -> dict:
    不符 = c.execute(
        """
        SELECT y.落号, y.帧号, y.序, y.云摘要, f.载荷摘要
        FROM 云落册 y
        JOIN 入帧簿 f ON f.帧号 = y.帧号
        WHERE y.环号=? AND y.云摘要 <> f.载荷摘要
        """,
        (环号,),
    ).fetchall()
    孤行 = c.execute(
        """
        SELECT y.落号, y.帧号 FROM 云落册 y
        LEFT JOIN 入帧簿 f ON f.帧号 = y.帧号
        WHERE y.环号=? AND f.帧号 IS NULL
        """,
        (环号,),
    ).fetchall()
    return {
        "哈希一致": not 不符 and not 孤行,
        "不符行数": len(不符) + len(孤行),
        "不符": [dict(r) for r in (list(不符) + list(孤行))],
    }
