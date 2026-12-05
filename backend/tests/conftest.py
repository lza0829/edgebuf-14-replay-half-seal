"""pytest 共享夹具：每个用例一个私有临时库 + 走完整 HTTP 栈的 TestClient。

- ``临时库`` 把 ``app.db`` 的目录/库路径 monkeypatch 到 ``tmp_path``，
  用例之间、与 ``test_主链冒烟.py`` 的 data-smoke 库、与脚本的临时库
  完全隔离；
- ``client`` 以上下文方式启动 FastAPI（触发 startup 建表/播种），
  料袋引擎与直接 API 断言都走同一个 client。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

后端根 = Path(__file__).resolve().parents[1]
if str(后端根) not in sys.path:
    sys.path.insert(0, str(后端根))


@pytest.fixture()
def 临时库(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    import app.db as db

    目录 = tmp_path / "edgebuf-test"
    目录.mkdir(parents=True, exist_ok=True)
    库 = 目录 / "边缓.db"
    monkeypatch.setattr(db, "数据目录", 目录)
    monkeypatch.setattr(db, "库路径", 库)
    return 库


@pytest.fixture()
def client(临时库: Path):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def 重放单个用例(client, 路径: Path):
    """用料袋引擎重放单个 JSON 用例，返回 (case, 轨迹, 失败列表)。"""
    from app.modules.料袋重放 import 载用例, 重放用例_http, 校验用例

    case = 载用例(路径)
    tr = 重放用例_http(client, case)
    失败 = 校验用例(case, tr)
    return case, tr, 失败
