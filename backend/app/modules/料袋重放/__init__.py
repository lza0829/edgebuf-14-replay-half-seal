"""料袋重放引擎：replay_half_ok / replay_half_torn 一键重放。

料袋是纯 JSON 用例，步骤通过与线上一致的 HTTP API（TestClient 亦可）
驱动；引擎负责：

- 定位两袋（环境变量 ``REPLAY_BAG_ROOT`` 优先，其次仓库根 / fixtures /
  backend 下的同名目录）；
- 按序执行步骤，支持 ``{{变量}}`` 模板与响应字段捕获；
- 记录每步状态码与响应体；
- 按用例 ``期望.断言`` 做声明式核证，返回失败串列表（空即全绿）。

三个 pytest 文件与 ``scripts/开窗冲补对撞.py`` 都走这一个引擎，
保证「袋里演的」与「测试断言的」是同一条路径。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

本文件 = Path(__file__).resolve()
后端根 = 本文件.parents[3]
仓库根 = 本文件.parents[4]

袋名_ok = "replay_half_ok"
袋名_torn = "replay_half_torn"


def 找料袋(名: str) -> Path:
    候选 = []
    env = os.environ.get("REPLAY_BAG_ROOT")
    if env:
        候选.append(Path(env) / 名)
    候选.extend(
        [
            仓库根 / 名,
            仓库根 / "fixtures" / 名,
            后端根 / 名,
            后端根 / "tests" / 名,
        ]
    )
    for p in 候选:
        if p.is_dir():
            return p
    试过 = "\n  ".join(str(p) for p in 候选)
    raise FileNotFoundError(f"找不到料袋目录 {名}，已找过：\n  {试过}")


def 列用例(袋名: str) -> list[Path]:
    目录 = 找料袋(袋名)
    return sorted(p for p in 目录.glob("*.json") if p.is_file())


def 载用例(路径: str | Path) -> dict:
    return json.loads(Path(路径).read_text(encoding="utf-8"))


def _渲染(值: Any, 变量: dict[str, str]) -> Any:
    if isinstance(值, str):
        for k, v in 变量.items():
            值 = 值.replace("{{" + k + "}}", str(v))
        return 值
    if isinstance(值, dict):
        return {k: _渲染(v, 变量) for k, v in 值.items()}
    if isinstance(值, list):
        return [_渲染(v, 变量) for v in 值]
    return 值


def 取路径(obj: Any, 路径: str) -> Any:
    cur = obj
    for 段 in 路径.split("."):
        if isinstance(cur, list) and 段.isdigit():
            cur = cur[int(段)]
        elif isinstance(cur, dict):
            if 段 not in cur:
                return None
            cur = cur[段]
        else:
            return None
    return cur


class 轨迹:
    def __init__(self, case: dict):
        self.case = case
        self.步: list[dict] = []
        self.变量: dict[str, Any] = {}
        self.末览: dict | None = None

    def 步骤们(self, 作: str) -> list[dict]:
        return [r for r in self.步 if r.get("作") == 作]

    def 第步(self, 作: str, 第: int = -1) -> dict | None:
        xs = self.步骤们(作)
        if not xs:
            return None
        return xs[第]


def _路由(step: dict) -> tuple[str, str, dict | None]:
    作 = step["作"]
    环 = step.get("环号", "环-节甲")
    if 作 == "清场":
        return "POST", "/api/清场归零", {}
    if 作 == "灌帧":
        return "POST", "/api/灌一撮帧", {"条数": int(step.get("条数", 3)), "环号": 环}
    if 作 == "钉水位":
        体 = {"环号": 环}
        if step.get("到序") is not None:
            体["到序"] = step["到序"]
        return "POST", "/api/钉确认水位", 体
    if 作 == "改溢策":
        return "POST", "/api/改溢策", {"策略": step.get("策略", "拒新"), "环号": 环}
    if 作 == "开窗":
        return "POST", "/api/开补传窗", {
            "环号": 环,
            "窗号": step.get("窗号", ""),
            "开窗键": step.get("开窗键", ""),
        }
    if 作 == "冲补":
        return "POST", "/api/冲补一截", {
            "环号": 环,
            "窗号": step.get("窗号", ""),
            "冲补键": step.get("冲补键", ""),
        }
    if 作 == "注入半截":
        return "POST", "/api/注入半截", {
            "形态": step["形态"],
            "窗号": step.get("窗号", ""),
            "环号": 环,
        }
    if 作 == "拉起":
        return "POST", "/api/半截拉起", {"环号": 环}
    if 作 == "核对":
        return "GET", f"/api/缓核对?环号={环}", None
    if 作 == "同票核证":
        return "GET", f"/api/同票核?环号={环}", None
    if 作 == "态势":
        return "GET", f"/api/同窗态势?环号={环}", None
    if 作 == "情览":
        return "GET", f"/api/情览?环号={环}" if False else "/api/情览", None
    if 作 == "列表":
        return "GET", f"/api/列表/{step['表']}", None
    if 作 == "原始":
        return step.get("方法", "POST"), step["路径"], step.get("体")
    raise ValueError(f"未知步骤作:{作}")


def 重放用例_http(client, case: dict) -> 轨迹:
    tr = 轨迹(case)
    for i, step in enumerate(case.get("步骤", [])):
        记录: dict[str, Any] = {"序": i, "作": step["作"], "请求": {}}
        try:
            方法, 路径, 体 = _路由(step)
            体 = _渲染(体, tr.变量) if 体 is not None else None
            记录["方法"] = 方法
            记录["路径"] = 路径
            记录["请求体"] = 体
            if 方法 == "GET":
                r = client.get(路径)
            else:
                r = client.post(路径, json=体 if 体 is not None else {})
            记录["状态"] = r.status_code
            try:
                记录["体"] = r.json()
            except Exception:
                记录["体"] = {"raw": r.text}
        except Exception as e:  # 重放引擎自身异常也要落痕，供核证判红
            记录["异常"] = f"{type(e).__name__}: {e}"
            记录["状态"] = -1
            记录["体"] = {}
        tr.步.append(记录)

        体 = 记录.get("体") if isinstance(记录.get("体"), dict) else {}
        for 变量名, 响应键 in (step.get("捕获") or {}).items():
            if 响应键 in 体:
                tr.变量[变量名] = 体[响应键]
        # 开窗/冲补/注入回执里的窗号、票号自动向后传递（后值覆盖前值）。
        if step["作"] in ("开窗", "冲补", "注入半截") and isinstance(体, dict):
            for k in ("窗号", "票号"):
                if 体.get(k):
                    tr.变量[k] = 体[k]
        览 = 体.get("情览") if isinstance(体, dict) else None
        if isinstance(览, dict) and "云落行" in 览:
            tr.末览 = 览
        if step["作"] == "情览" and isinstance(体, dict) and "环容量" in 体:
            tr.末览 = 体
    return tr


def _断言一项(a: dict, tr: 轨迹) -> str | None:
    查 = a.get("查")
    期望 = a.get("等于", a.get("值"))
    if "等于变量" in a:
        期望 = tr.变量.get(a["等于变量"])
    if 查 == "步体":
        rec = tr.第步(a["作"], int(a.get("第", -1)))
        if rec is None:
            return f"断言失败：缺少步骤 {a['作']}"
        实际 = 取路径(rec.get("体", {}), a["路径"])
        if a.get("非空") and not 实际:
            return f"断言失败：{a['作']}.{a['路径']} 应为非空，实际 {实际!r}"
        if "长度" in a:
            try:
                长 = len(实际)
            except TypeError:
                return f"断言失败：{a['作']}.{a['路径']} 不可取长度：{实际!r}"
            if 长 != a["长度"]:
                return f"断言失败：{a['作']}.{a['路径']} 长度={长}，期望 {a['长度']}"
        if "不等于变量" in a:
            别的 = tr.变量.get(a["不等于变量"])
            if 实际 == 别的:
                return (
                    f"断言失败：{a['作']}.{a['路径']}={实际!r} 不应复用变量 "
                    f"{a['不等于变量']}={别的!r}"
                )
            return None
        if "包含" in a:
            if not (isinstance(实际, str) and a["包含"] in 实际):
                return f"断言失败：{a['作']}.{a['路径']}={实际!r}，应包含 {a['包含']!r}"
        elif "等于" in a or "值" in a or "等于变量" in a:
            if 实际 != 期望:
                return f"断言失败：{a['作']}.{a['路径']}={实际!r}，期望 {期望!r}"
        return None
    if 查 == "步状态":
        rec = tr.第步(a["作"], int(a.get("第", -1)))
        if rec is None:
            return f"断言失败：缺少步骤 {a['作']}"
        if rec.get("状态") != 期望:
            return f"断言失败：{a['作']} 状态={rec.get('状态')}，期望 {期望}"
        return None
    if 查 == "列表行数":
        表 = a.get("表")
        匹配 = [
            r for r in tr.步
            if r.get("作") == "列表"
            and (表 is None or str(r.get("路径", "")).endswith(f"/{表}"))
        ]
        if not 匹配:
            return f"断言失败：缺少列表步骤 {表 or ''}"
        rec = 匹配[int(a.get("第", -1))]
        实际 = rec.get("体")
        if not isinstance(实际, list) or len(实际) != 期望:
            return f"断言失败：列表 {表} 第{a.get('第', -1)}次 行数={len(实际) if isinstance(实际, list) else '非列表'}，期望 {期望}"
        return None
    if 查 == "览":
        if tr.末览 is None:
            return "断言失败：尚无情览快照"
        实际 = 取路径(tr.末览, a["路径"])
        if 实际 != 期望:
            return f"断言失败：情览.{a['路径']}={实际!r}，期望 {期望!r}"
        return None
    if 查 == "末核对":
        rec = tr.第步("核对", -1)
        if rec is None:
            return "断言失败：没有核对步骤"
        实际 = 取路径(rec.get("体", {}), a["路径"])
        if 实际 != 期望:
            return f"断言失败：末核对.{a['路径']}={实际!r}，期望 {期望!r}"
        return None
    if 查 == "变量":
        名 = a["名"]
        if "存在" in a:
            if (名 in tr.变量) != bool(a["存在"]):
                return f"断言失败：变量 {名} 存在性={名 in tr.变量}，期望 {a['存在']}"
            return None
        实际 = tr.变量.get(名)
        if 实际 != 期望:
            return f"断言失败：变量 {名}={实际!r}，期望 {期望!r}"
        return None
    if 查 == "步数":
        实际 = len(tr.步骤们(a["作"]))
        if 实际 != 期望:
            return f"断言失败：步骤 {a['作']} 共 {实际} 步，期望 {期望}"
        return None
    return f"断言失败：未知查法 {查}"


def 校验用例(case: dict, tr: 轨迹) -> list[str]:
    失败: list[str] = []
    for rec in tr.步:
        if rec.get("异常"):
            失败.append(f"步骤{rec['序']}({rec['作']}) 引擎异常：{rec['异常']}")
        step = case["步骤"][rec["序"]]
        if "期望状态" in step and rec.get("状态") != step["期望状态"]:
            失败.append(
                f"步骤{rec['序']}({rec['作']}) HTTP {rec.get('状态')}，"
                f"期望 {step['期望状态']}；体={str(rec.get('体'))[:200]}"
            )
    for a in case.get("期望", {}).get("断言", []):
        err = _断言一项(a, tr)
        if err:
            失败.append(err)
    return 失败


def 重放袋(client, 袋名: str) -> list[dict]:
    """重放整袋，返回每用例结果：{文件, 用例, 轨迹, 失败}。"""
    结果 = []
    for 路径 in 列用例(袋名):
        case = 载用例(路径)
        tr = 重放用例_http(client, case)
        失败 = 校验用例(case, tr)
        结果.append(
            {
                "袋": 袋名,
                "文件": 路径.name,
                "用例": case.get("用例", 路径.stem),
                "轨迹": tr,
                "失败": 失败,
            }
        )
    return 结果
