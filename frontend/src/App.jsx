import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Comparison from "./components/Comparison";
import "./components/fine-emotion.css";
import "./components/insights.css";
import {
  Activity,
  BarChart3,
  Clock3,
  FileUp,
  FlaskConical,
  Download,
  FileDown,
  History,
  LoaderCircle,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  Users,
} from "lucide-react";

import {
  analyzeLocal,
  getAnalysis,
  createAnalysis,
  createDownload,
  createExport,
  getErrorMessage,
  getHistory,
  hasEmotionModel,
  getTask,
  resolveAssetUrl,
} from "./api";

const KeywordChart = lazy(() =>
  import("./components/Charts").then((module) => ({
    default: module.KeywordChart,
  })),
);
const TimelineChart = lazy(() =>
  import("./components/Charts").then((module) => ({
    default: module.TimelineChart,
  })),
);

const insight = (name) =>
  lazy(() => import("./components/Insights").then((m) => ({ default: m[name] })));
const MoodPanels = insight("MoodPanels");
const PeakMessages = insight("PeakMessages");
const WordNetwork = insight("WordNetwork");

const initialOptions = {
  emotion_mode: "rules",
  top_n: 20,
  bucket_seconds: 10,
  window_seconds: 3,
  peak_count: 5,
};

function formatTime(totalSeconds = 0) {
  const seconds = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return `${minutes}:${String(remainder).padStart(2, "0")}`;
}

function formatNumber(value) {
  return new Intl.NumberFormat("zh-CN", { notation: "compact", maximumFractionDigits: 1 }).format(
    Number(value || 0),
  );
}

function Metric({ icon: Icon, label, value, accent }) {
  return (
    <div className="metric">
      <span className={`metric-icon ${accent}`}>
        <Icon size={18} />
      </span>
      <div>
        <span>{label}</span>
        <strong>{value}</strong>
      </div>
    </div>
  );
}

function RecentAnalyses({ history, failed, loadHistory, busyAction, openLocal }) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("");
  const [limit, setLimit] = useState(12);
  const term = query.trim().toLowerCase();
  const matches = history.filter(({ video }) => {
    const current = video.metadata?.emotion_mode === "fine" ? "fine" : "rules";
    const fields = [video.title, video.bvid, video.owner_name, video.metadata?.part_title];
    return (!mode || mode === current) && fields.join(" ").toLowerCase().includes(term);
  });
  return (
    <section className="history-section">
      <div className="panel-title history-title">
        <div>
          <History size={18} />
          <h3>最近分析</h3>
        </div>
        <button
          className="icon-button"
          type="button"
          onClick={loadHistory}
          title="刷新历史记录"
        >
          <RefreshCw size={17} />
        </button>
      </div>
      {failed && <p className="history-empty" role="alert">历史记录刷新失败，请稍后重试。</p>}
      {history.length > 0 && (
        <div className="history-tools">
          <input
            type="search"
            placeholder="搜索标题、BV 号或 UP 主"
            aria-label="搜索最近分析"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setLimit(12);
            }}
          />
          <select
            aria-label="筛选历史情绪模式"
            value={mode}
            onChange={(event) => {
              setMode(event.target.value);
              setLimit(12);
            }}
          >
            <option value="">全部模式</option>
            <option value="fine">本地 AI</option>
            <option value="rules">词典</option>
          </select>
          <span role="status">最近 {history.length} 条中匹配 {matches.length} 条</span>
        </div>
      )}
      {matches.length ? (
        <div className="history-list">
          {matches.slice(0, limit).map((item) => (
            <button
              className="history-item"
              key={item.video.id}
              type="button"
              disabled={Boolean(busyAction)}
              onClick={() => openLocal("history", item.video.id)}
            >
              <span className="history-cover">
                {item.video.cover_url ? (
                  <img src={item.video.cover_url} alt="" referrerPolicy="no-referrer" />
                ) : (
                  <Play size={18} />
                )}
              </span>
              <span className="history-copy">
                <strong title={item.video.title}>
                  {item.video.metadata?.page && `P${item.video.metadata.page} · `}
                  {item.video.title}
                </strong>
                <span>
                  {item.video.metadata?.emotion_mode === "fine" ? "本地 AI · " : ""}
                  {item.video.owner_name || item.video.bvid}
                </span>
              </span>
              <span className="history-count">
                {formatNumber(item.analysis.total_danmaku)} 条
              </span>
              <Clock3 size={16} />
            </button>
          ))}
        </div>
      ) : (
        !failed && <p className="history-empty">{history.length ? "没有匹配的分析记录" : "暂无分析记录"}</p>
      )}
      {matches.length > limit && (
        <button type="button" className="icon-text-button history-more" onClick={() => setLimit(limit + 12)}>
          显示更多记录
        </button>
      )}
    </section>
  );
}

function App() {
  const [comparing, setComparing] = useState(window.location.hash === "#compare");
  const [selected, setSelected] = useState(0);
  const [url, setUrl] = useState("");
  const [options, setOptions] = useState(initialOptions);
  const [modelReady, setModelReady] = useState(null);
  useEffect(() => {
    let active = true;
    hasEmotionModel()
      .then((ready) => {
        if (!active) return;
        setModelReady(ready);
        if (ready) setOptions((o) => ({ ...o, emotion_mode: "fine" }));
      })
      .catch(() => {
        if (active) setModelReady(false);
      });
    return () => {
      active = false;
    };
  }, []);
  const [task, setTask] = useState(null);
  const [result, setResult] = useState(null);
  const [fromHistory, setFromHistory] = useState(false);
  const [historyFailed, setHistoryFailed] = useState(false);
  const [history, setHistory] = useState([]);
  const [error, setError] = useState("");
  const [busyAction, setBusyAction] = useState("");

  const loadHistory = useCallback(async () => {
    try {
      setHistory(await getHistory(50));
      setHistoryFailed(false);
    } catch {
      setHistoryFailed(true);
    }
  }, []);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const choosePeak = (index) => {
    setSelected(index);
    document.getElementById("peak-detail")?.scrollIntoView({ block: "start", behavior: "smooth" });
  };

  const openLocal = async (kind, input) => {
    if (busyAction) return;
    setBusyAction(kind);
    setError("");
    try {
      if (kind === "xml" && input.size > 2 * 1024 * 1024)
        throw new Error("请选择不超过 2 MiB 的 XML 文件");
      const next =
        kind === "history" ? await getAnalysis(input) : await analyzeLocal(options, input);
      setSelected(0);
      setResult(next);
      setFromHistory(kind === "history");
      setUrl(next.video.url || "");
      if (kind !== "history") await loadHistory();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusyAction("");
    }
  };

  const pollTask = useCallback(async (taskId) => {
    for (let attempt = 0; attempt < 180; attempt += 1) {
      const nextTask = await getTask(taskId);
      setTask(nextTask);
      if (nextTask.status === "success") return nextTask;
      if (nextTask.status === "failed") throw new Error(nextTask.error);
      await new Promise((resolve) => window.setTimeout(resolve, 1_000));
    }
    throw new Error("任务处理超时，请稍后在历史记录中查看");
  }, []);

  const handleAnalyze = async (event) => {
    event.preventDefault();
    setError("");
    setTask(null);
    setResult(null);
    setFromHistory(false);
    setSelected(0);
    setBusyAction("analysis");
    try {
      const createdTask = await createAnalysis({ url, ...options });
      setTask(createdTask);
      const completedTask =
        createdTask.status === "success" ? createdTask : await pollTask(createdTask.id);
      setResult(completedTask.result);
      setUrl(completedTask.result.video.url);
      await loadHistory();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyAction("");
    }
  };

  const handleExport = async () => {
    if (!result?.video?.id) return;
    setBusyAction("export");
    setError("");
    try {
      const exported = await createExport(result.video.id);
      const link = document.createElement("a");
      link.download = exported.file_name;
      link.href = resolveAssetUrl(exported.file_url);
      document.body.append(link);
      link.click();
      link.remove();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyAction("");
    }
  };

  const handleDownload = async () => {
    if (!result?.video?.url) return;
    setBusyAction("download");
    setError("");
    try {
      const createdTask = await createDownload(result.video.url);
      const completedTask =
        createdTask.status === "success" ? createdTask : await pollTask(createdTask.id);
      window.open(resolveAssetUrl(completedTask.file_url), "_blank", "noopener,noreferrer");
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyAction("");
    }
  };

  const video = result?.video;
  const recentFine = history.find((item) => item.video.metadata?.emotion_mode === "fine");
  const analysis = result?.analysis;
  const metadata = video?.metadata || {};
  const peak = analysis?.peak_segments?.[selected];
  const analysisKey = video?.id + "_" + analysis?.updated_at;
  const progress = task?.status === "success" ? 100 : task?.progress || 0;
  const taskActive =
    busyAction === "analysis" && task && !["success", "failed"].includes(task.status);

  const metricItems = useMemo(() => {
    if (!analysis) return [];
    return [
      {
        icon: Activity,
        label: "分析弹幕",
        value: formatNumber(analysis.total_danmaku),
        accent: "cyan",
      },
      {
        icon: BarChart3,
        label: "分钟均值",
        value: analysis.metrics.average_per_minute,
        accent: "pink",
      },
      {
        icon: Sparkles,
        label: "峰值密度",
        value: `${analysis.metrics.peak_per_second}/s`,
        accent: "green",
      },
      metadata.local
        ? {
            icon: Users,
            label: "共现词对",
            value: analysis.insights?.cooccurrence?.pair_count ?? "—",
            accent: "gold",
          }
        : { icon: Users, label: "视频播放", value: formatNumber(metadata.views), accent: "gold" },
    ];
  }, [analysis, metadata.views, metadata.local]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <img src="/img/about.png" alt="" />
          <div>
            <strong>Bili Danmaku Insight</strong>
            <span>弹幕洞察工作台</span>
          </div>
        </div>
        <a
          className="github-link"
          href="https://github.com/burtshann/bili-danmaku-insight"
          target="_blank"
          rel="noreferrer"
        >
          GitHub
        </a>
      </header>

      <main>
        <nav className="mode-tabs" aria-label="分析模式">
          {["单视频分析", "多视频对比"].map((label, i) => (
            <button
              key={label}
              aria-pressed={comparing === Boolean(i)}
              disabled={Boolean(busyAction)}
              onClick={() => {
                setComparing(Boolean(i));
                window.history.replaceState(null, "", i ? "#compare" : "#single");
              }}
            >
              {label}
            </button>
          ))}
        </nav>
        <section className="emotion-mode" aria-label="情绪分析模式">
          <b>情绪识别</b>
          <div className="switcher">
            <button
              type="button"
              disabled={Boolean(busyAction) || modelReady === null}
              aria-pressed={options.emotion_mode === "rules"}
              onClick={() => setOptions((o) => ({ ...o, emotion_mode: "rules" }))}
            >
              词典 · 快速
            </button>
            <button
              type="button"
              disabled={Boolean(busyAction) || !modelReady}
              aria-pressed={options.emotion_mode === "fine"}
              onClick={() => setOptions((o) => ({ ...o, emotion_mode: "fine" }))}
            >
              本地 AI · 细粒度
            </button>
          </div>
          <small>
            {modelReady === null
              ? "检查本机模型…"
              : !modelReady
                ? "本地模型未就绪，可用词典分析"
                : options.emotion_mode === "fine"
                  ? "11 类具体情绪、中性和待判断 · 多标签 · 仅影响新分析"
                  : "正面、中性、负面 · 仅影响新分析"}
          </small>
        </section>
        <div hidden={!comparing}>
          <Comparison
            history={history}
            busy={Boolean(busyAction)}
            setBusy={setBusyAction}
            refresh={loadHistory}
            pollTask={pollTask}
            options={{ ...initialOptions, emotion_mode: options.emotion_mode }}
          />
        </div>
        {!comparing && (
          <>
            <section className="query-band" aria-labelledby="query-title">
              <div className="section-heading">
                <div>
                  <span className="eyebrow">NEW ANALYSIS</span>
                  <h1 id="query-title">分析 Bilibili 视频弹幕</h1>
                </div>
                <span className="api-status">
                  <i /> {import.meta.env.MODE === "localpreview" ? "本机体验版" : "API v1"}
                </span>
              </div>

              <form className="analysis-form" onSubmit={handleAnalyze}>
                <label className="url-field">
                  <Search size={19} />
                  <span className="sr-only">Bilibili 视频链接或 BV 号</span>
                  <input
                    type="text"
                    value={url}
                    onChange={(event) => {
                      setUrl(event.target.value);
                      setError("");
                    }}
                    placeholder="粘贴视频链接或输入 BV 号"
                    required
                    disabled={Boolean(busyAction)}
                  />
                </label>
                <button className="primary-button" type="submit" disabled={Boolean(busyAction)}>
                  {busyAction === "analysis" ? (
                    <LoaderCircle className="spin" size={18} />
                  ) : (
                    <Play size={18} />
                  )}
                  {busyAction === "analysis" ? "分析中" : "开始分析"}
                </button>
              </form>

              <div className="source-tools">
                {recentFine && (
                  <button
                    type="button"
                    disabled={Boolean(busyAction)}
                    onClick={() => openLocal("history", recentFine.video.id)}
                  >
                    <History size={15} />
                    查看最近 AI 结果
                  </button>
                )}
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() => {
                    setUrl("https://www.bilibili.com/video/BV1qW4y1a7fU/");
                    setError("");
                  }}
                >
                  <Play size={15} />
                  填入真实视频 · Python 导学
                </button>
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() => openLocal("demo")}
                >
                  <FlaskConical size={15} />
                  {busyAction === "demo" ? "正在分析…" : "体验模拟示例"}
                </button>
                <input
                  className="sr-only"
                  type="file"
                  accept=".xml,text/xml,application/xml"
                  id="xml-file"
                  tabIndex={-1}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (file) openLocal("xml", file);
                  }}
                />
                <button
                  type="button"
                  disabled={Boolean(busyAction)}
                  onClick={() => document.getElementById("xml-file").click()}
                >
                  <FileUp size={15} />
                  {busyAction === "xml" ? "正在导入…" : "导入弹幕 XML"}
                </button>
                <span>UTF-8 · 最大 2 MiB · 片段原文会保存在分析历史中</span>
              </div>
              <details className="advanced-options">
                <summary>分析参数</summary>
                <div className="option-grid">
                  {[
                    ["top_n", "关键词数量", 5, 50],
                    ["bucket_seconds", "时间桶（秒）", 5, 60],
                    ["window_seconds", "峰值窗口（秒）", 1, 15],
                    ["peak_count", "精彩片段数量", 1, 10],
                  ].map(([key, label, min, max]) => (
                    <label key={key}>
                      <span>{label}</span>
                      <input
                        type="number"
                        min={min}
                        max={max}
                        value={options[key]}
                        onChange={(event) =>
                          setOptions((current) => ({
                            ...current,
                            [key]: Number(event.target.value),
                          }))
                        }
                      />
                    </label>
                  ))}
                </div>
              </details>

              {taskActive && (
                <div className="progress-row" role="status">
                  <span>任务处理中</span>
                  <div className="progress-track">
                    <i style={{ width: `${progress}%` }} />
                  </div>
                  <strong>{progress}%</strong>
                </div>
              )}
              {error && (
                <div className="error-banner" role="alert">
                  {error}
                  {error.includes("已暂停在线请求") && (
                    <p>
                      请在浏览器确认原视频能正常打开。若也显示 412，请检查 B
                      站是否使用直连网络，稍后再试。也可以先查看下方历史记录或导入 XML。
                    </p>
                  )}
                </div>
              )}
            </section>

            {analysis ? (
              <>
                <section className="video-strip">
                  <div className="video-identity">
                    {video.cover_url ? (
                      <img src={video.cover_url} alt="" referrerPolicy="no-referrer" />
                    ) : (
                      <div className="cover-placeholder">
                        <Play />
                      </div>
                    )}
                    <div>
                      <span>
                        {metadata.local === "demo" ? (
                          "模拟数据 · 离线示例"
                        ) : metadata.local === "xml" ? (
                          "本地文件 · 时长按最后一条估计"
                        ) : (
                          <>
                            {video.bvid}
                            {metadata.page ? ` · P${metadata.page}` : ""} ·{" "}
                            {fromHistory ? "历史记录" : metadata.cached ? "缓存" : "在线读取"}
                            {metadata.fetched_at &&
                              ` · ${new Date(metadata.fetched_at).toLocaleString("zh-CN")}`}
                          </>
                        )}
                      </span>
                      <h2 title={video.title}>{video.title}</h2>
                      <p>
                        {video.owner_name || "未知 UP 主"} · {formatTime(video.duration_seconds)}
                        {!metadata.local && " · 仅统计接口返回的弹幕，播放量为整部视频累计值"}
                      </p>
                    </div>
                  </div>
                  <div className="action-row">
                    <button
                      className="icon-text-button"
                      type="button"
                      onClick={handleExport}
                      disabled={Boolean(busyAction)}
                    >
                      <FileDown size={17} /> 导出 Excel
                    </button>
                    {!metadata.local && (
                      <button
                        className="icon-text-button"
                        type="button"
                        onClick={handleDownload}
                        disabled={Boolean(busyAction)}
                      >
                        <Download size={17} /> 下载视频
                      </button>
                    )}
                  </div>
                </section>

                <section className="metric-grid" aria-label="核心指标">
                  {metricItems.map((item) => (
                    <Metric key={item.label} {...item} />
                  ))}
                </section>

                <section className="dashboard-grid">
                  <Suspense fallback={<div className="chart-loading">分析载入中</div>}>
                    <MoodPanels key={analysisKey} analysis={analysis} onSelect={choosePeak} />
                  </Suspense>
                  <article className="panel timeline-panel">
                    <div className="panel-title">
                      <div>
                        <Activity size={18} />
                        <h3>弹幕密度时间轴</h3>
                      </div>
                      <span>{analysis.metrics.bucket_seconds}s / 桶</span>
                    </div>
                    <Suspense fallback={<div className="chart-loading">图表载入中</div>}>
                      <TimelineChart
                        items={analysis.timeline}
                        peaks={analysis.peak_segments}
                        onSelect={choosePeak}
                      />
                    </Suspense>
                  </article>

                  <article className="panel peaks-panel" id="peak-detail">
                    <div className="panel-title">
                      <div>
                        <Sparkles size={18} />
                        <h3>精彩片段</h3>
                      </div>
                      <span>{analysis.metrics.window_seconds}s 窗口</span>
                    </div>
                    <ol className="peak-list">
                      {analysis.peak_segments.map((item, index) => (
                        <li key={`${item.start}-${item.end}`}>
                          <button
                            type="button"
                            className="peak-choice"
                            aria-pressed={index === selected}
                            onClick={() => setSelected(index)}
                            disabled={!item.messages}
                          >
                            <span className="peak-rank">{String(index + 1).padStart(2, "0")}</span>
                            <div>
                              <strong>
                                {formatTime(item.start)} - {formatTime(item.end)}
                              </strong>
                              <span>{item.count} 条弹幕</span>
                            </div>
                            {index === 0 && <span className="peak-label">最高峰</span>}
                          </button>
                        </li>
                      ))}
                    </ol>
                    <Suspense fallback={null}>
                      <PeakMessages
                        key={analysisKey + "-" + selected}
                        peak={peak}
                        rank={selected + 1}
                      />
                    </Suspense>
                  </article>

                  <article className="panel keyword-panel">
                    <div className="panel-title">
                      <div>
                        <BarChart3 size={18} />
                        <h3>高频关键词</h3>
                      </div>
                      <span>Top {Math.min(10, analysis.top_words.length)}</span>
                    </div>
                    <Suspense fallback={<div className="chart-loading">图表载入中</div>}>
                      <KeywordChart items={analysis.top_words} />
                    </Suspense>
                  </article>

                  {analysis.insights?.cooccurrence && (
                    <Suspense fallback={<div className="chart-loading">关系图载入中</div>}>
                      <WordNetwork key={analysisKey} graph={analysis.insights.cooccurrence} />
                    </Suspense>
                  )}
                </section>
              </>
            ) : (
              <section className="empty-state">
                <div className="empty-mark">
                  <Activity size={28} />
                </div>
                <h2>哪些瞬间让观众产生共鸣？</h2>
                <p>输入 BV 号，或先用 374 条模拟弹幕体验情绪变化、片段原文和关键词共现。</p>
                <button
                  type="button"
                  className="primary-button try-example"
                  disabled={Boolean(busyAction)}
                  onClick={() => openLocal("demo")}
                >
                  <FlaskConical size={17} />{" "}
                  {busyAction === "demo" ? "分析模拟弹幕中…" : "查看示例分析"}
                </button>
              </section>
            )}

            <RecentAnalyses
              history={history}
              failed={historyFailed}
              loadHistory={loadHistory}
              busyAction={busyAction}
              openLocal={openLocal}
            />
          </>
        )}
      </main>
    </div>
  );
}

export default App;
