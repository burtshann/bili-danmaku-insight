import { useMemo, useState } from "react";
import { ScanHeart } from "lucide-react";
import EChart from "./EChart";

const time = (t) => Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
export default function FineEmotion({ data, total }) {
  const { counts, series, seconds, words } = data;
  const names = Object.keys(counts).filter((k) => k !== "中性" && k !== "待判断");
  const top = [...names].sort((a, b) => counts[b] - counts[a])[0];
  const [name, pick] = useState(counts[top] ? top : counts["中性"] ? "中性" : "待判断");
  const [bucket, select] = useState(null);
  const values = series.map((row) => row.counts[name]);
  const peak = Math.max(...values);
  const active = bucket ?? values.indexOf(peak);
  const maximum = Math.max(...names.map((k) => counts[k]), 1);
  const option = useMemo(
    () => ({
      tooltip: { renderMode: "richText", confine: true },
      radar: {
        indicator: Object.keys(counts)
          .filter((k) => !["中性", "待判断"].includes(k))
          .map((k) => ({ name: k, max: maximum })),
        radius: "64%",
        splitNumber: 4,
        axisName: { color: "#52667c", fontSize: 12 },
        axisNameGap: 8,
        splitLine: { lineStyle: { color: "#dce5eb" } },
        axisLine: { lineStyle: { color: "#dce5eb" } },
        splitArea: { areaStyle: { color: ["#fff", "#f7fafc"] } },
      },
      series: [
        {
          type: "radar",
          symbolSize: 5,
          color: "#068f9f",
          areaStyle: { opacity: 0.22 },
          data: [
            {
              name: "命中条数",
              value: Object.entries(counts)
                .filter(([k]) => !["中性", "待判断"].includes(k))
                .map(([, v]) => v),
            },
          ],
        },
      ],
    }),
    [counts, maximum],
  );
  return (
    <article className="panel fine-panel">
      <div className="panel-title">
        <div>
          <ScanHeart size={18} />
          <h3>细粒度情绪</h3>
        </div>
        <span>本地 AI · 规则补充</span>
      </div>
      <div className="fine-meta">
        <span>分析 {total.toLocaleString()} 条</span>
        <span>多情绪 {data.multi} 条</span>
        <span>规则补充 {data.rule_added} 条</span>
        <span>中性 {counts["中性"]} 条</span>
        <span>待判断 {counts["待判断"]} 条</span>
      </div>
      <div className="fine-body">
        <div className="fine-radar">
          <EChart option={option} ariaLabel="11 类具体情绪雷达图，另列中性与待判断" />
          <small>各轴上限 {maximum} 条 · 不含中性与待判断</small>
        </div>
        <div className="fine-map">
          <div className="fine-head">
            <b>情绪热力图</b>
            <small>{seconds} 秒 / 格 · 每行独立色阶</small>
          </div>
          {Object.keys(counts).map((k) => {
            const high = Math.max(1, ...series.map((row) => row.counts[k]));
            return (
              <div key={k} className={"heat-row" + (name === k ? " current" : "")}>
                <button
                  aria-pressed={name === k}
                  onClick={() => {
                    pick(k);
                    select(null);
                  }}
                >
                  {k}
                </button>
                <div
                  className="heat-track"
                  onClick={(e) => {
                    const rect = e.currentTarget.getBoundingClientRect();
                    const idx = Math.floor(((e.clientX - rect.left) / rect.width) * series.length);
                    pick(k);
                    select(Math.max(0, Math.min(series.length - 1, idx)));
                  }}
                >
                  {series.map((row, i) => (
                    <i
                      key={row.start}
                      title={k + " · " + time(row.start) + " · " + row.counts[k] + " 条"}
                      className={name === k && active === i ? "current-cell" : ""}
                      style={{
                        backgroundColor: row.counts[k]
                          ? "rgba(0,143,158," + (0.18 + (0.82 * row.counts[k]) / high) + ")"
                          : "#edf2f6",
                      }}
                    />
                  ))}
                </div>
                <span>{counts[k]}</span>
              </div>
            );
          })}
          <div className="heat-axis">
            <span>0:00</span>
            <span>{time(series.at(-1).start + seconds)}</span>
          </div>
        </div>
      </div>
      <div className="fine-explore" aria-live="polite">
        <b>
          {name} · {counts[name]} 条 ({((100 * counts[name]) / total).toFixed(1)}%)
        </b>
        <span>
          {counts[name]
            ? (bucket === null ? "最集中时段 " : "选中时段 ") +
              time(series[active].start) +
              " – " +
              time(series[active].start + seconds) +
              " · " +
              values[active] +
              " 条"
            : "本次未检出"}
        </span>
        {bucket !== null && <button onClick={() => select(null)}>定位最高峰</button>}
        <span>该类高频词　{words[name].join(" · ") || "暂无"}</span>
      </div>
      <div className="behavior">
        <b>互动行为</b>
        {Object.entries(data.behaviors).map(([k, v]) => (
          <span key={k}>
            {k} {v}
          </span>
        ))}
      </div>
      <p className="footnote">
        点击情绪名称定位最高峰，点击色块查看时段。每条最多 3 个情绪，比例可超过
        100%。行为按规则估计。复读指
        {data.repeat_window_seconds ? `${data.repeat_window_seconds} 秒内` : "全片中"}
        相同文本至少出现 3 次，仅统计符合条件的弹幕。
      </p>
      <details>
        <summary>模型与统计说明</summary>
        <p>
          {data.model} · ONNX CPU · {data.revision.slice(0, 8)} · {data.method} · {data.unique} 种文本 ·{" "}
          {(data.elapsed_ms / 1000).toFixed(2)} 秒
        </p>
        <p>
          模型输出 28
          个标签分数，按产品口径归类，未达阈值单列为待判断。感动包含感谢与关心，困惑含好奇。弹幕短语会补充标签，反讽、语境和网络梗可能导致误判。下方三分类由独立词典计算。
        </p>
      </details>
    </article>
  );
}
