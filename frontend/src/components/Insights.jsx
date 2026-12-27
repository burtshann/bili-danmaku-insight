import { useMemo, useState } from "react";
import {
  AudioLines,
  ChevronLeft,
  ChevronRight,
  MessagesSquare,
  Network,
  PieChart,
} from "lucide-react";
import EChart from "./EChart";
import FineEmotion from "./FineEmotion";

const labels = { positive: "正面", neutral: "中性", negative: "负面" };
const keys = Object.keys(labels);
const colors = ["#079e91", "#8195b2", "#eb6379"];
const pct = (n, total) => (total ? ((n * 100) / total).toFixed(1) + "%" : "—");
const stamp = (t, precise = false) => {
  const ms = Math.round(t * 1000);
  return (
    Math.floor(ms / 60000) +
    ":" +
    String(Math.floor(ms / 1000) % 60).padStart(2, "0") +
    (precise ? "." + String(ms % 1000).padStart(3, "0") : "")
  );
};

function Distribution({ counts, total }) {
  const option = useMemo(
    () => ({
      color: colors,
      animationDuration: 350,
      tooltip: { trigger: "item", renderMode: "richText" },
      series: [
        {
          type: "pie",
          radius: ["65%", "89%"],
          startAngle: 105,
          padAngle: 2,
          label: { show: false },
          itemStyle: { borderRadius: 4 },
          data: keys.map((k) => ({ value: counts[k], name: labels[k] })),
        },
      ],
    }),
    [counts],
  );
  return (
    <article className="panel mood-share">
      <div className="panel-title">
        <div>
          <PieChart size={18} />
          <h3>情感占比</h3>
        </div>
        <span>本地词典估计</span>
      </div>
      <div className="share-body">
        <div className="ring">
          <EChart option={option} ariaLabel="正面、中性及负面弹幕占比环形图" />
          <div>
            <strong>{total.toLocaleString()}</strong>条弹幕
          </div>
        </div>
        <div className="share-list">
          {keys.map((key, i) => (
            <div key={key}>
              <i style={{ background: colors[i] }} />
              {labels[key]}
              <b>{pct(counts[key], total)}</b>
              <span>{counts[key]} 条</span>
            </div>
          ))}
        </div>
      </div>
      <p className="footnote">中性包含未识别和情绪相抵的弹幕。反讽、谐音梗可能误判。</p>
    </article>
  );
}

function MoodTrend({ series, seconds, peaks, onSelect }) {
  const [ratio, setRatio] = useState(false);
  const option = useMemo(
    () => ({
      color: colors,
      animationDuration: 350,
      tooltip: {
        trigger: "axis",
        renderMode: "richText",
        confine: true,
        valueFormatter: (v) => (v == null ? "—" : v + (ratio ? "%" : " 条")),
      },
      grid: { left: 4, right: 16, top: 16, bottom: 8, containLabel: true },
      xAxis: {
        type: "category",
        boundaryGap: false,
        data: series.map((d) => stamp(d.start)),
        axisLabel: { color: "#68798c", hideOverlap: true },
        axisTick: { show: false },
        axisLine: { lineStyle: { color: "#dde3ea" } },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: ratio ? 100 : undefined,
        minInterval: 1,
        axisLabel: { color: "#68798c", formatter: ratio ? "{value}%" : "{value}" },
        splitLine: { lineStyle: { color: "#e8edf3", type: "dashed" } },
      },
      series: keys.map((k) => ({
        name: labels[k],
        type: "line",
        symbol: "circle",
        symbolSize: 6,
        showSymbol: series.length < 80,
        lineStyle: { width: 2 },
        areaStyle: { opacity: 0.055 },
        data: series.map((d) => {
          const n = d.positive + d.negative + d.neutral;
          return ratio ? (n ? Number(((100 * d[k]) / n).toFixed(1)) : null) : d[k];
        }),
      })),
    }),
    [series, ratio],
  );
  const goToPeak = ({ dataIndex }) => {
    const row = series[dataIndex];
    if (!peaks.length || !row) return;
    const mid = (row.start + row.end) / 2;
    const distances = peaks.map((p) => Math.abs((p.start + p.end) / 2 - mid));
    onSelect(distances.indexOf(Math.min(...distances)));
  };
  return (
    <article className="panel mood-trend">
      <div className="panel-title">
        <div>
          <AudioLines size={18} />
          <h3>情绪变化</h3>
        </div>
        <div className="switcher">
          {["条数", "占比"].map((name, i) => (
            <button
              key={name}
              aria-pressed={ratio === Boolean(i)}
              onClick={() => setRatio(Boolean(i))}
            >
              {name}
            </button>
          ))}
        </div>
      </div>
      <div className="trend-legend">
        {keys.map((key, i) => (
          <span key={key}>
            <i style={{ background: colors[i] }} />
            {labels[key]}
          </span>
        ))}
        <span>{seconds} 秒 / 段</span>
      </div>
      <EChart
        option={option}
        ariaLabel="正面、中性、负面弹幕分时折线图"
        onPoint={goToPeak}
        gridClick
      />
      <p className="footnote">
        点击图中任一时段，查看距离该时段中心最近的精彩片段。无弹幕时占比留空。
      </p>
    </article>
  );
}

export function MoodPanels({ analysis, onSelect }) {
  const sentiment = analysis.insights?.sentiment;
  if (!sentiment)
    return <div className="legacy-note">这条历史记录没有情感及原文数据，重新分析即可补充。</div>;
  return (
    <>
      {analysis.insights.emotion?.method ? (
        <FineEmotion data={analysis.insights.emotion} total={analysis.total_danmaku} />
      ) : analysis.insights.emotion?.warning ? (
        <div className="legacy-note" role="alert">
          {analysis.insights.emotion.warning}
        </div>
      ) : (
        <p className="legacy-note">
          这次分析使用词典三分类。切换到本地 AI 后，重新分析即可查看细粒度情绪。
        </p>
      )}
      <Distribution counts={sentiment.counts} total={analysis.total_danmaku} />
      <MoodTrend
        series={sentiment.series}
        seconds={analysis.metrics.bucket_seconds}
        peaks={analysis.peak_segments}
        onSelect={onSelect}
      />
    </>
  );
}

export function PeakMessages({ peak, rank }) {
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(0);
  if (!peak?.messages) return null;
  const rows = peak.messages.filter(
    (m) =>
      filter === "all" ||
      m.sentiment === filter ||
      m.emotions?.includes(filter) ||
      m.behaviors?.includes(filter),
  );
  const fineFilters = [
    ...new Set(peak.messages.flatMap((m) => [...(m.emotions || []), ...(m.behaviors || [])])),
  ];
  const pages = Math.max(1, Math.ceil(rows.length / 6));
  return (
    <div className="peak-messages">
      <div className="message-head">
        <div>
          <MessagesSquare size={17} />
          <b>片段 {rank} · 弹幕原文</b>
          <span>
            {stamp(peak.start, true)} – {stamp(peak.end, true)}
          </span>
        </div>
        <div className="switcher">
          {["all", ...keys].map((k) => (
            <button
              key={k}
              aria-pressed={k === filter}
              onClick={() => {
                setFilter(k);
                setPage(0);
              }}
            >
              {labels[k] || "全部"}{" "}
              {k === "all"
                ? peak.messages.length
                : peak.messages.filter((m) => m.sentiment === k).length}
            </button>
          ))}
        </div>
      </div>
      {fineFilters.length > 0 && (
        <div className="filter-emotion">
          {fineFilters.map((k) => (
            <button
              key={k}
              aria-pressed={filter === k}
              onClick={() => {
                setFilter(k === filter ? "all" : k);
                setPage(0);
              }}
            >
              {k}{" "}
              {
                peak.messages.filter((m) => m.emotions?.includes(k) || m.behaviors?.includes(k))
                  .length
              }
            </button>
          ))}
        </div>
      )}
      {peak.count > peak.messages.length && (
        <p className="footnote">
          共 {peak.count} 条，仅保存前 {peak.messages.length} 条，筛选针对已保存弹幕。
        </p>
      )}
      {rows.slice(page * 6, page * 6 + 6).map((m, i) => (
        <div className="message-line" key={i}>
          <time>{stamp(m.time, true)}</time>
          <span className={"tone " + m.sentiment}>{labels[m.sentiment]}</span>
          <span>
            {m.text}
            {m.truncated ? "…（已截短）" : ""}
            {m.emotions && (
              <small className="msg-emotion">
                {m.emotions
                  .map((k) => k + (m.rule_added.includes(k) ? "（规则补充）" : ""))
                  .join(" · ")}
                {m.review_reason && "（" + m.review_reason + "）"}
                {m.behaviors.length > 0 && " ｜ " + m.behaviors.join(" · ")}
              </small>
            )}
          </span>
        </div>
      ))}
      {!rows.length && <p className="empty-chart">该片段没有匹配的弹幕</p>}
      {pages > 1 && (
        <div className="pager">
          <button
            className="icon-button"
            aria-label="上一页"
            disabled={!page}
            onClick={() => setPage(page - 1)}
          >
            <ChevronLeft size={16} />
          </button>
          {page + 1} / {pages}
          <button
            className="icon-button"
            aria-label="下一页"
            disabled={page + 1 >= pages}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      )}
    </div>
  );
}

export function WordNetwork({ graph }) {
  const [focus, setFocus] = useState("");
  const nodes = graph.nodes;
  const edges = graph.edges;
  const visible = focus ? edges.filter((e) => e.source === focus || e.target === focus) : edges;
  const option = useMemo(() => {
    const strongest = edges[0]?.count || 1;
    const neighbors = new Set(
      edges
        .filter((e) => [e.source, e.target].includes(focus))
        .flatMap((e) => [e.source, e.target]),
    );
    return {
      animationDuration: 350,
      tooltip: {
        renderMode: "richText",
        confine: true,
        formatter: (p) =>
          p.dataType === "edge"
            ? p.data.source + " × " + p.data.target + "  ·  " + p.data.value + " 条"
            : p.data.name + "  ·  " + p.data.value + " 条",
      },
      series: [
        {
          type: "graph",
          layout: "circular",
          left: "14%",
          top: "15%",
          bottom: "15%",
          right: "14%",
          circular: { rotateLabel: false },
          emphasis: { focus: "adjacency" },
          label: {
            show: true,
            color: "#22384a",
            fontSize: 11,
            fontWeight: 600,
            backgroundColor: "rgba(255,255,255,.82)",
            borderRadius: 4,
            padding: [2, 3],
            formatter: (p) => p.name.slice(0, 6),
          },
          data: nodes.map((n, i) => ({
            name: n.name,
            value: n.count,
            symbolSize: 16 + 26 * Math.sqrt(n.count / nodes[0].count),
            itemStyle: {
              color:
                n.name === focus ? "#fb7299" : ["#75d8cd", "#91cdf1", "#ffcb90", "#e8afe4"][i % 4],
              opacity: !focus || neighbors.has(n.name) ? 1 : 0.2,
            },
          })),
          links: edges.map((e) => {
            const active = !focus || e.source === focus || e.target === focus;
            return {
              ...e,
              value: e.count,
              lineStyle: {
                curveness: 0.12,
                color: focus ? "#0f9eaa" : "#63b3c7",
                width: 1 + (5 * e.count) / strongest,
                opacity: active ? 0.68 : 0.07,
              },
            };
          }),
        },
      ],
    };
  }, [nodes, edges, focus]);
  return (
    <article className="panel network-panel">
      <div className="panel-title">
        <div>
          <Network size={18} />
          <h3>关键词共现</h3>
        </div>
        <span>
          展示 {edges.length} / {graph.pair_count} 组
        </span>
      </div>
      {edges.length ? (
        <div className="network-body">
          <EChart
            option={option}
            ariaLabel="关键词共现关系网络"
            onPoint={(p) => {
              if (p.dataType === "node") setFocus(p.name === focus ? "" : p.name);
            }}
          />
          <div className="pair-list">
            <select
              aria-label="筛选共现关键词"
              value={focus}
              onChange={(e) => setFocus(e.target.value)}
            >
              <option value="">全部关键词</option>
              {nodes.map((n) => (
                <option key={n.name}>{n.name}</option>
              ))}
            </select>
            <ol>
              {visible.map((e) => (
                <li key={e.source + "-" + e.target}>
                  <span>
                    {e.source} · {e.target}
                  </span>
                  <b>{e.count} 条</b>
                </li>
              ))}
            </ol>
          </div>
        </div>
      ) : (
        <p className="empty-chart">还没有高频词在同一条弹幕中共同出现</p>
      )}
      <p className="footnote">
        同条弹幕中的一对词只计一次。线越粗，共现越多。点击节点筛选，最多展示 30 组。
      </p>
    </article>
  );
}
