import { useState, useRef } from "react";
import { ArrowLeftRight, FileDown, ListVideo, X, Check } from "lucide-react";
import { getParts, createAnalysis, compareVideos, exportComparison, getErrorMessage } from "../api";
import "./comparison.css";

const number = (n) => (n == null ? "—" : n.toLocaleString("zh-CN", { maximumFractionDigits: 2 }));
const duration = (s) =>
  s == null ? "—" : Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
const moods = [
  ["positive", "正面"],
  ["neutral", "中性"],
  ["negative", "负面"],
];
const identifier = (video) => video.url || "local-" + video.id;
const fromHistory = ({ video: v, analysis: a }) => ({
  key: identifier(v),
  id: v.id,
  title: v.title,
  page: v.metadata?.page,
  source:
    v.metadata?.local === "demo" ? "模拟示例" : v.metadata?.local === "xml" ? "本地 XML" : v.bvid,
  detail:
    number(a.total_danmaku) + " 条 · " + (v.metadata?.emotion_mode === "fine" ? "本地 AI" : "词典"),
});
const label = (item) => (item.page ? "P" + item.page + " · " : "") + item.title;
function Mood({ row }) {
  return (
    <div className="compare-mood">
      <div aria-hidden="true">
        {moods.map(([key]) => (
          <i
            key={key}
            className={key}
            style={{ width: (100 * row.counts[key]) / (row.total || 1) + "%" }}
          />
        ))}
      </div>
      <small>
        {moods
          .map(
            ([key, name]) =>
              name +
              " " +
              (row.total ? ((100 * row.counts[key]) / row.total).toFixed(1) + "%" : "—"),
          )
          .join(" · ")}
      </small>
    </div>
  );
}

function Report({ data, busy, download, edit }) {
  const { rows, overall } = data;
  const max = Math.max(...rows.map((r) => r.per_minute || 0), 1);
  const varied = new Set(rows.map((r) => r.window)).size > 1;
  return (
    <section className="query-band compare-report">
      <div className="compare-heading">
        <h1>对比结果</h1>
        <div>
          <button className="icon-text-button" disabled={busy} onClick={edit}>
            调整选择
          </button>
          <button className="primary-button" disabled={busy} onClick={download}>
            <FileDown size={16} />
            导出对比报告
          </button>
        </div>
      </div>
      <div className="compare-stats">
        {[
          [rows.length, "选中项"],
          [number(overall.total), "弹幕总数"],
          [duration(overall.seconds), "总时长 · 分:秒"],
          [number(overall.per_minute), "每分钟弹幕"],
        ].map(([n, title]) => (
          <div key={title}>
            <small>{title}</small>
            <strong>{n}</strong>
          </div>
        ))}
      </div>
      <div className="overall-mood">
        <b>词典倾向</b>
        <Mood row={overall} />
      </div>
      {rows.some((r) => r.fine) && <FineComparison rows={rows} overall={overall} />}
      <h2>逐项对比</h2>
      <p>蓝条按每分钟弹幕数比较。整体密度按总时长加权，情绪占比按弹幕条数计算。</p>
      {varied && <p>各项的高峰窗口长度不同，请结合窗口秒数查看峰值。</p>}
      {rows.map((r) => (
        <article key={r.id} className="compare-row">
          <div className="compare-identity">
            <small>
              {r.source} {r.page ? " · P" + r.page : ""} · {duration(r.seconds)} · {number(r.total)}{" "}
              条
            </small>
            <h3 title={r.video_title}>{r.title}</h3>
            <small>
              {r.fetched_at ? "读取" : "分析"}于{" "}
              {new Date(r.fetched_at || r.updated_at).toLocaleString("zh-CN")}
            </small>
          </div>
          <div className="velocity">
            <b>{number(r.per_minute)}</b> 条/分钟
            <div>
              <i style={{ width: ((r.per_minute || 0) / max) * 100 + "%" }} />
            </div>
            <small>
              峰值 {r.peak_count ?? "—"} 条 / {r.window ?? "—"} 秒 · 起点 {duration(r.peak_start)}
            </small>
          </div>
          <Mood row={r} />
          {r.warning && <small>{r.warning}</small>}
          <div className="compare-words">
            {r.keywords.map((w) => (
              <span key={w.word}>
                {w.word} {w.count}
              </span>
            ))}
          </div>
        </article>
      ))}
      <p>
        只汇总所选记录。在线样本可能不完整，XML
        时长按最后一条弹幕估算。三分类由本地词典估计，未识别的表达计入中性。
      </p>
    </section>
  );
}

function FineComparison({ rows, overall }) {
  const names = Object.keys(rows.find((r) => r.fine).fine.counts);
  return (
    <div className="compare-fine">
      <h2>细粒度情绪对比</h2>
      <p>
        {overall.fine
          ? "按总弹幕数计算命中率，每条可有多个标签。"
          : "部分记录缺少细粒度结果，或模型版本、统计方法不同。仅逐项显示，可回单视频页重新分析。"}
      </p>
      <div>
        <table>
          <thead>
            <tr>
              <th>情绪</th>
              {rows.map((r, i) => (
                <th key={r.id} title={r.video_title}>
                  {i + 1} · {r.title.slice(0, 10)}
                </th>
              ))}
              {overall.fine && <th>合计</th>}
            </tr>
          </thead>
          <tbody>
            {names.map((k) => (
              <tr key={k}>
                <th>{k}</th>
                {(overall.fine ? [...rows, overall] : rows).map((r, i) => {
                  const n = r.fine?.counts[k],
                    pct = r.fine ? (100 * n) / Math.max(1, r.total) : 0;
                  return (
                    <td
                      key={i}
                      style={{
                        background:
                          "linear-gradient(to right,#cfefed " + pct + "%,transparent " + pct + "%)",
                      }}
                    >
                      {r.fine ? n + " · " + pct.toFixed(1) + "%" : "—"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function Comparison({ history, busy, setBusy, refresh, pollTask, options }) {
  const [url, setUrl] = useState("");
  const [catalog, setCatalog] = useState(null);
  const [picked, setPicked] = useState([]);
  const [query, setQuery] = useState("");
  const [report, setReport] = useState(null);
  const [notice, setNotice] = useState("");
  const [progress, setProgress] = useState("");
  const top = useRef(null);
  const recent = history.map(fromHistory);
  const byUrl = new Map(recent.map((r) => [r.key, r]));
  const choices = catalog
    ? catalog.parts.map((p) => ({
        key: p.url,
        url: p.url,
        page: p.page,
        title: p.title,
        source: catalog.bvid,
        detail: duration(p.seconds) + (byUrl.has(p.url) ? " · 已分析" : " · 待分析"),
        id: byUrl.get(p.url)?.id,
      }))
    : recent;
  const visible = choices.filter((c) =>
    (label(c) + " " + c.source).toLowerCase().includes(query.trim().toLowerCase()),
  );
  const goTop = () => top.current?.scrollIntoView({ block: "start" });
  function toggle(c) {
    setNotice("");
    setPicked((old) =>
      old.some((x) => x.key === c.key)
        ? old.filter((x) => x.key !== c.key)
        : old.length < 6
          ? [...old, c]
          : old,
    );
  }
  async function lookup(e) {
    e.preventDefault();
    setBusy("parts");
    setNotice("");
    setCatalog(null);
    setQuery("");
    try {
      const data = await getParts(url.trim());
      setCatalog(data);
    } catch (err) {
      setNotice(getErrorMessage(err));
    } finally {
      setBusy("");
    }
  }
  async function run(list) {
    setBusy("comparison");
    setNotice("");
    goTop();
    const ready = [],
      failures = [];
    try {
      for (const [i, c] of list.entries()) {
        if (c.id) {
          ready.push(c);
          continue;
        }
        setProgress("读取第 " + (i + 1) + " / " + list.length + " 项 · P" + c.page);
        try {
          const task = await createAnalysis({ url: c.url, ...options });
          const done = task.status === "success" ? task : await pollTask(task.id);
          ready.push({ ...c, id: done.result.video.id });
        } catch (err) {
          const message = getErrorMessage(err);
          failures.push(c.source + " P" + c.page + "：" + message);
          if (/暂停在线请求|请求过于频繁|超时/.test(message)) break;
        }
      }
      setPicked(list.map((item) => ready.find((r) => r.key === item.key) || item));
      if (list.some((c) => !c.id)) await refresh();
      if (failures.length) {
        setNotice(
          "已就绪 " +
            ready.length +
            " / " +
            list.length +
            " 项。未生成不完整报告，请移除失败项或稍后重试。" +
            failures.join(" "),
        );
        return;
      }
      setProgress("汇总分析结果…");
      setReport(await compareVideos(ready.map((c) => c.id)));
      goTop();
    } catch (err) {
      setNotice(getErrorMessage(err));
    } finally {
      setBusy("");
      setProgress("");
    }
  }
  async function download() {
    setBusy("comparison-export");
    setNotice("");
    try {
      await exportComparison(report.rows);
    } catch (err) {
      setNotice(getErrorMessage(err));
    } finally {
      setBusy("");
    }
  }
  return (
    <div className="compare" ref={top}>
      {notice && (
        <div role="alert" className="error-banner">
          {notice}
        </div>
      )}
      {report ? (
        <Report
          data={report}
          download={download}
          busy={busy}
          edit={() => {
            setReport(null);
            setNotice("");
            goTop();
          }}
        />
      ) : (
        <section className="query-band">
          <div className="compare-heading">
            <h1>多视频与分集对比</h1>
            {recent.length >= 2 && (
              <button
                className="icon-text-button"
                disabled={busy}
                onClick={() => run(recent.slice(0, 2))}
              >
                对比最近两项
              </button>
            )}
          </div>
          <p>
            从历史记录选 2–6
            项，或逐个输入链接读取分集。已分析的内容直接复用，新增项按默认参数依次分析并保存。
          </p>
          <form className="analysis-form" onSubmit={lookup}>
            <label className="url-field">
              <ListVideo size={19} />
              <input
                value={url}
                disabled={busy}
                required
                aria-label="对比视频链接或 BV 号"
                placeholder="粘贴视频链接或 BV 号"
                onChange={(e) => {
                  setUrl(e.target.value);
                  setCatalog(null);
                  setQuery("");
                }}
              />
            </label>
            <button className="primary-button" disabled={busy} type="submit">
              读取分集
            </button>
          </form>
          <div className="compare-source">
            <button
              disabled={busy}
              onClick={() => {
                setCatalog(null);
                setQuery("");
                setNotice("");
              }}
            >
              最近分析 ({recent.length})
            </button>
            <button
              disabled={busy}
              onClick={() => {
                setUrl("BV1qW4y1a7fU");
                setCatalog(null);
                setQuery("");
              }}
            >
              填入 Python 课程
            </button>
          </div>
          <div className="compare-pick">
            <div>
              <h2>{catalog ? catalog.title + " · " + catalog.parts.length + " 集" : "最近分析"}</h2>
              <input
                className="compare-filter"
                placeholder="搜索标题、BV 号或 P 编号"
                aria-label="筛选可选项"
                value={query}
                disabled={busy}
                onChange={(e) => setQuery(e.target.value)}
              />
              <div className="compare-list" key={catalog?.bvid || "history"}>
                {visible.map((c) => {
                  const on = picked.some((i) => i.key === c.key);
                  return (
                    <button
                      className="compare-choice"
                      key={c.key}
                      aria-pressed={on}
                      disabled={busy || (!on && picked.length === 6)}
                      onClick={() => toggle(c)}
                    >
                      <span>{on && <Check size={15} />}</span>
                      <div>
                        <b title={label(c)}>{label(c)}</b>
                        <small>
                          {c.source} · {c.detail}
                          {catalog?.current === c.page && catalog ? " · 链接所在集" : ""}
                        </small>
                      </div>
                    </button>
                  );
                })}
                {!visible.length && (
                  <p>
                    {query
                      ? "未找到匹配记录"
                      : "暂无历史记录。可先输入链接读取分集，或在单视频分析中导入 XML。"}
                  </p>
                )}
              </div>
            </div>
            <aside>
              <h2>已选 {picked.length} / 6</h2>
              {picked.length === 0 && <p>选择分集后，可继续读取其他视频。这里只统计勾选的内容。</p>}
              {picked.map((c) => (
                <button
                  className="picked-item"
                  key={c.key}
                  disabled={busy}
                  onClick={() => toggle(c)}
                  aria-label={"移除 " + label(c)}
                >
                  <div>
                    <b title={label(c)}>{label(c)}</b>
                    <small>
                      {c.source} · {c.id ? "已有记录" : "待分析"}
                    </small>
                  </div>
                  <X size={15} />
                </button>
              ))}
              <button
                className="primary-button"
                disabled={busy || picked.length < 2}
                onClick={() => run(picked)}
              >
                <ArrowLeftRight size={16} />
                开始对比
              </button>
            </aside>
          </div>
          {busy && (
            <p role="status" className="compare-progress">
              {progress || "正在读取分集…"}
            </p>
          )}
        </section>
      )}
    </div>
  );
}
