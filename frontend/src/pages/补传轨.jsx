import React, { useEffect, useState } from "react";
import { api } from "../api.js";

// 补传轨页：窗徽与云落行数同源于 GET /api/同窗态势（后端同一连接同一批读），
// 动作后态势快照与两张表一起刷新，保证「页上窗徽跟云落行数同源刷新」。
export default function 补传轨() {
  const [窗, set窗] = useState([]);
  const [云, set云] = useState([]);
  const [势, set势] = useState(null);
  const [错, set错] = useState("");
  const [讯, set讯] = useState("");
  const [忙, set忙] = useState(false);
  const [开窗键, set开窗键] = useState("");
  const [冲补键, set冲补键] = useState("");
  const [窗号, set窗号] = useState("");

  const 刷 = async () => {
    const [w, y, s] = await Promise.all([
      api("/api/列表/补传轨"),
      api("/api/列表/云落册"),
      api("/api/同窗态势"),
    ]);
    set窗(w);
    set云(y);
    set势(s);
  };

  useEffect(() => {
    刷().catch((e) => set错(e.message));
  }, []);

  const 跑 = async (kind) => {
    set错("");
    set讯("");
    set忙(true);
    try {
      if (kind === "开窗") {
        const r = await api("/api/开补传窗", {
          method: "POST",
          body: JSON.stringify({ 开窗键: 开窗键.trim() }),
        });
        if (r && r.窗号) set窗号(r.窗号); // 开窗后自动带上窗号，便于同窗冲补
        set讯(r && r.幂等重放 ? `开窗键幂等重放：${r.窗号}` : `已开窗立票：${r?.窗号 ?? ""}`);
      } else if (kind === "冲补") {
        const r = await api("/api/冲补一截", {
          method: "POST",
          body: JSON.stringify({ 窗号: 窗号.trim(), 冲补键: 冲补键.trim() }),
        });
        set讯(
          r && r.幂等重放
            ? `冲补键幂等重放：${r.票号} 云落 ${r.落数} 行`
            : `同窗同票收口：票 ${r?.票号 ?? ""}，云落 ${r?.落数 ?? 0} 行`,
        );
      } else if (kind === "拉起") {
        const r = await api("/api/半截拉起", { method: "POST", body: "{}" });
        set讯(
          r && r.红
            ? `半截拉起红→回前：补偿 ${r.回前.length} 张票（错码 ${r.错码}），核对位 ${r.核对位}；请换新键再开窗收口`
            : `半截拉起完成：清残复帧 ${r?.清缓回滚?.复帧 ?? 0}，核对位 ${r?.核对位 ?? ""}`,
        );
      }
      await 刷();
    } catch (e) {
      set错(e.message);
    } finally {
      set忙(false);
    }
  };

  const colsW = 窗[0] ? Object.keys(窗[0]) : [];
  const colsC = 云[0] ? Object.keys(云[0]) : [];
  const 徽 = 势?.窗徽;
  const 红 = 势 && (势.核对位 !== "通过" || (徽?.半截 ?? 0) > 0);

  return (
    <div className="卡">
      <h2>补传轨 · 开窗冲补同票收口</h2>

      {/* 同源徽标条：窗徽四态 + 云落行 + 核对位/错码/形态，全部来自 /api/同窗态势 */}
      {势 && (
        <ul className={`徽 态条 ${红 ? "红条" : "绿条"}`}>
          <li className={红 ? "红b" : "绿b"}>
            <b>{势.核对位}</b>
            <span>核对位</span>
          </li>
          <li>
            <b>{势.错码 || "无"}</b>
            <span>固定错码</span>
          </li>
          <li>
            <b>{势.交错形态 || "—"}</b>
            <span>交错形态</span>
          </li>
          <li><b>{徽?.开 ?? 0}</b><span>窗·开</span></li>
          <li><b>{徽?.收 ?? 0}</b><span>窗·收</span></li>
          <li><b>{徽?.废 ?? 0}</b><span>窗·废</span></li>
          <li className={(徽?.半截 ?? 0) > 0 ? "红b" : ""}>
            <b>{徽?.半截 ?? 0}</b><span>窗徽·半截</span>
          </li>
          <li className={红 ? "红b" : "绿b"}>
            <b>{势.云落行}</b><span>云落行（同源）</span>
          </li>
        </ul>
      )}

      <div className="行 键行">
        <input
          className="键"
          value={开窗键}
          onChange={(e) => set开窗键(e.target.value)}
          placeholder="开窗键（连点同键幂等，可留空）"
        />
        <button className="珀" disabled={忙} onClick={() => 跑("开窗")}>开补传窗</button>
        <input
          className="键"
          value={窗号}
          onChange={(e) => set窗号(e.target.value)}
          placeholder="窗号（冲补目标，留空取当前开窗）"
        />
        <input
          className="键"
          value={冲补键}
          onChange={(e) => set冲补键(e.target.value)}
          placeholder="冲补键（与开窗键拆开，可留空）"
        />
        <button disabled={忙} onClick={() => 跑("冲补")}>冲补一截</button>
        <button className="危" disabled={忙} onClick={() => 跑("拉起")}>半截拉起</button>
        <button className="次" disabled={忙} onClick={() => 刷().catch((e) => set错(e.message))}>刷新</button>
      </div>

      {错 && <div className="错">✗ {错}（固定交错错码：补传冲交错）</div>}
      {讯 && <div className="讯">✓ {讯}</div>}

      {势?.明细?.length > 0 && (
        <>
          <h2>同票核证明细（{势.明细.length} 条残态）</h2>
          <table>
            <thead>
              <tr>
                <th>票号</th><th>窗号</th><th>形态</th><th>窗态</th><th>票态</th>
                <th>云落数</th><th>水位前</th><th>当前确认序</th><th>水位互斥漂</th>
              </tr>
            </thead>
            <tbody>
              {势.明细.map((d) => (
                <tr key={d.票号 || d.窗号} className="红行">
                  <td>{d.票号}</td>
                  <td>{d.窗号}</td>
                  <td>{d.形态}</td>
                  <td>{d.窗态}</td>
                  <td>{d.票态}</td>
                  <td>{d.云落数}</td>
                  <td>{d.水位前}</td>
                  <td>{d.当前已确认序}</td>
                  <td>{String(d.水位互斥漂)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h2>窗（补传轨）</h2>
      <table>
        <thead><tr>{colsW.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>
          {窗.map((r, i) => (
            <tr key={i} className={r.态 === "废" ? "废行" : r.态 === "开" ? "开行" : ""}>
              {colsW.map((c) => <td key={c}>{String(r[c])}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <h2>云落册（按票号旁听派生）</h2>
      <table>
        <thead><tr>{colsC.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>
          {云.map((r, i) => (
            <tr key={i}>{colsC.map((c) => <td key={c}>{String(r[c])}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
