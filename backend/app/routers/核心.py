from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import 连接
from app.modules import 边缓栈

api = APIRouter()


class 灌入体(BaseModel):
    条数: int = Field(default=3, ge=1, le=16)
    环号: str = "环-节甲"


class 水位体(BaseModel):
    环号: str = "环-节甲"
    到序: int | None = None


class 溢策体(BaseModel):
    策略: str
    环号: str = "环-节甲"


class 窗体(BaseModel):
    环号: str = "环-节甲"
    窗号: str = ""
    开窗键: str = ""
    冲补键: str = ""


class 注入体(BaseModel):
    形态: str
    窗号: str = ""
    环号: str = "环-节甲"


def _run(fn, *a, **k):
    c = 连接()
    try:
        return fn(c, *a, **k)
    except 边缓栈.边缓异常 as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    finally:
        c.close()


@api.get("/api/情览")
def 情览():
    return _run(边缓栈.情览)


@api.post("/api/清场归零")
def 清场归零():
    return _run(边缓栈.清场归零)


@api.post("/api/灌一撮帧")
def 灌一撮帧(body: 灌入体):
    return _run(边缓栈.灌一撮帧, body.条数, body.环号)


@api.post("/api/钉确认水位")
def 钉确认水位(body: 水位体):
    return _run(边缓栈.钉确认水位, body.环号, body.到序)


@api.post("/api/改溢策")
def 改溢策(body: 溢策体):
    return _run(边缓栈.改溢策, body.策略, body.环号)


@api.post("/api/压满溢弃")
def 压满溢弃(body: 窗体):
    return _run(边缓栈.压满溢弃, body.环号)


@api.post("/api/开补传窗")
def 开补传窗(body: 窗体):
    return _run(边缓栈.开补传窗, body.环号, body.开窗键)


@api.post("/api/冲补一截")
def 冲补一截(body: 窗体):
    return _run(边缓栈.冲补一截, body.窗号, body.环号, body.冲补键)


@api.post("/api/半截清缓")
def 半截清缓(body: 窗体):
    return _run(边缓栈.半截清缓, body.环号)


@api.post("/api/半截拉起")
def 半截拉起(body: 窗体):
    return _run(边缓栈.半截拉起, body.环号)


@api.post("/api/注入半截")
def 注入半截(body: 注入体):
    return _run(边缓栈.注入半截, body.形态, body.窗号, body.环号)


@api.get("/api/缓核对")
def 缓核对(环号: str = "环-节甲"):
    return _run(边缓栈.缓核对, 环号)


@api.get("/api/同票核")
def 同票核(环号: str = "环-节甲"):
    return _run(边缓栈.同票核证, 环号)


@api.get("/api/同窗态势")
def 同窗态势(环号: str = "环-节甲"):
    return _run(边缓栈.同窗态势, 环号)


@api.get("/api/列表/{name}")
def 列表(name: str):
    return _run(边缓栈.列表, name)
