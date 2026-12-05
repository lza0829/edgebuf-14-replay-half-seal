import React, { useEffect, useState } from "react";
import { api } from "../api.js";

// 缓核对：窗号 / 窗态 / 云落有无 / 在环对照同批核证。
// 有同票交错时核对位=未过、错码固定「补传冲交错」；
// 处置顺序固定：先点「半截拉起」把残票回前（红→回前），
// 再到「补传轨」用全新开窗键/冲补键同窗收口转绿。
export default function 缓核对() {
  const [k, setK] = useState(null);
  const [错, set错] = useState("");
  const [讯, set讯] = useState("");
  const [忙, set忙] = useState(false);

  const 刷 = async () => {
    const d = await api("/api/缓核对");
    setK(d);
    return d;
  };

  useEffect(() => {
    刷().catch((e) => set错(e.message));
  }, []);

  const 动作 = async (kind) => {
    set错("");
    set讯("");
    set忙(true);
    try {
      if (kind === "核证") {
        const d = await api("/api/同票核");
        set讯(`同票核证通过：核对位 ${d.核对位}，窗徽 ${JSON.stringify(d.窗徽)}`);
      } else if (kind === "清缓") {
        const r = await api("/api/半截清缓", { method: "POST", body: "{}" });
        set讯(`已造经典清缓半截态：环已用 ${r?.环已用 ?? 0}（水位仍确认 ${r?.水位仍确认 ?? ""}）`);
      } else if (kind === "拉起") {
        const r = await api("/api/半截拉起", { method: "POST", body: "{}" });
        if (r && r.红) {
          set讯(
            `半截拉起：核红 ${r.回前.length} 张票并按票回前，错码 ${r.错码}；` +
            `窗徽/云落已回到执行前（云落 ${r.情览?.云落行}、已确认序 ${r.情览?.已确认序}、环已用 ${r.情览?.环已用}），` +
            `当前核对位 ${r.核对位}。请去补传轨换新键再收口。`,
          );
        } else {
          set讯(
            `半截拉起：无同票残票；清残帧复帧 ${r?.清缓回滚?.复帧 ?? 0}、环已用 ${r?.清缓回滚?.环已用 ?? ""}，核对位 ${r?.核对位 ?? ""}`,
          );
        }
      }
      await 刷();
    } catch (e) {
      // /api/同票核 在有红时返回 400，detail 就是固定错码「补传冲交错」。
      set错(e.message);
    } finally {
      set忙(false);
    }
  };

  const 红 = k && k.核对位 !== "通过";
  const 徽 = k?.窗徽;

  return (
    <div className="卡">
      <h2>缓核对 · 同窗同票核证</h2>
      <div className="行">
        <button className="珀" disabled={忙} onClick={() => 刷().catch((e) => set错(e.message))}>再核一次</button>
        <button className="次" disabled={忙} onClick={() => 动作("核证")}>同票核证</button>
        <button className="次" disabled={忙} onClick={() => 动作("清缓")}>半截清缓（造残）</button>
        <button className="危" disabled={忙} onClick={() => 动作("拉起")}>半截拉起（回前）</button>
      </div>

      {错 && <div className="错">✗ {错}</div>}
      {讯 && <div className="讯">✓ {讯}</div>}

      {红 && (
        <div className="警">
          核证未齐：<b>{k.核对位}</b> · 固定错码 <b className="码">{k.错码 || "补传冲交错"}</b>
          {k.交错形态 ? <> · 交错形态 <b>{k.交错形态}</b></> : null}
          。请先「半截拉起」回前（窗徽与云落回到执行前），再到补传轨用全新开窗键/冲补键同窗收口。
        </div>
      )}

      {k && (
        <ul className={`徽 态条 ${红 ? "红条" : "绿条"}`}>
          <li className={红 ? "红b" : "绿b"}><b>{k.核对位}</b><span>核对位</span></li>
          <li><b>{k.错码 || "无"}</b><span>错码（固定可断言）</span></li>
          <li><b>{k.交错形态 || "—"}</b><span>交错形态</span></li>
          <li><b>{String(k.环占用对齐)}</b><span>环占用对齐</span></li>
          <li><b>{String(k.水位未越尾)}</b><span>水位未越尾</span></li>
          <li><b>{String(k.半截脏)}</b><span>经典半截脏</span></li>
          <li><b>{k.云落行}</b><span>云落行</span></li>
          <li><b>{徽?.开 ?? 0}</b><span>窗徽·开</span></li>
          <li><b>{徽?.收 ?? 0}</b><span>窗徽·收</span></li>
          <li><b>{徽?.废 ?? 0}</b><span>窗徽·废</span></li>
          <li className={(徽?.半截 ?? 0) > 0 ? "红b" : ""}><b>{徽?.半截 ?? 0}</b><span>窗徽·半截</span></li>
          <li><b>{String(k.哈希一致)}</b><span>云落哈希对拍</span></li>
        </ul>
      )}

      {k?.同票明细?.length > 0 && (
        <>
          <h2>同票交错明细（{k.同票明细.length}）</h2>
          <table>
            <thead>
              <tr>
                <th>票号</th><th>窗号</th><th>形态</th><th>窗态</th><th>票态</th>
                <th>云落数</th><th>起序</th><th>止序</th><th>水位前</th>
                <th>当前确认序</th><th>水位互斥漂</th><th>开窗键</th><th>冲补键</th>
              </tr>
            </thead>
            <tbody>
              {k.同票明细.map((d) => (
                <tr key={d.票号 || d.窗号} className="红行">
                  <td>{d.票号}</td>
                  <td>{d.窗号}</td>
                  <td>{d.形态}</td>
                  <td>{d.窗态}</td>
                  <td>{d.票态}</td>
                  <td>{d.云落数}</td>
                  <td>{d.起序}</td>
                  <td>{d.止序}</td>
                  <td>{d.水位前}</td>
                  <td>{d.当前已确认序}</td>
                  <td>{String(d.水位互斥漂)}</td>
                  <td>{d.开窗键}</td>
                  <td>{d.冲补键}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
