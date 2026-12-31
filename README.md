# Bili Danmaku Insight

中文 · [English](#english)

**[下载 Windows v1.2.0](https://github.com/burtshann/bili-danmaku-insight/releases/download/v1.2.0/Bili-Danmaku-Insight-1.2.0-windows.zip)** · [发布说明与校验文件](https://github.com/burtshann/bili-danmaku-insight/releases/tag/v1.2.0) · [安装与升级](docs/windows-preview.md)

**多视频与分集对比** · 从“多视频对比”选取 2–6 个视频或分集，查看逐项和整体统计，导出 Excel。[体验步骤与实测结果](docs/phase2.md)

**细粒度情绪识别** · 选择“本地 AI · 细粒度”，查看 11 类具体情绪、中性和待判断。点热力图定位时段，在精彩片段查看待判断原因，按提问、复读等行为筛选弹幕。可从导出的 Excel 生成标注表，离线评估规则效果。[模型安装、统计口径与标注评估](docs/emotions.md) · [跨视频抽样、阈值与上下文实验](docs/emotion-study.md)

输入 B 站视频链接或 BV 号，查看观众在哪几秒集中发弹幕、当时在聊什么，以及哪些词经常一起出现。也可以导入本地弹幕 XML，或用内置的 374 条模拟弹幕离线体验。

[功能与技术笔记（PDF）](docs/bili-danmaku-insight-v1.2.0-guide-zh.pdf) · [本机运行与 412 排查](docs/phase1.md) · [本机验收与架构图](docs/preflight.md) · [版本变更](CHANGELOG.md) · [示例 XML](docs/sample-danmaku.xml)

## 一次真实分析

[黑马程序员 Python 导学视频 · P1](https://www.bilibili.com/video/BV1qW4y1a7fU/) 长 6 分 54 秒。本次收到 1,200 条有效弹幕，最密集的 3 秒出现在开头，共 43 条。“打卡”和“第一天”在 48 条弹幕里同时出现。

| 情绪分布与时间趋势 | 高频词与共现关系 |
| --- | --- |
| ![P1 课程的弹幕统计、情绪占比和趋势](docs/course-sentiment.jpg) | ![P1 课程的高频词和共现网络](docs/course-keywords.jpg) |

截图来自一次本机运行。弹幕统计只覆盖接口当次返回的数据，播放量为整部视频的累计值。图中的词典三分类把未识别的表达归入中性。启用本地模型后，页面会额外展示多标签情绪，并单列证据不足的弹幕。

## 使用流程

1. **选择数据。** 点击“填入真实视频 · Python 导学”再点“开始分析”，或粘贴自己的链接。用 `?p=2` 指定第 2 P，各分 P 单独保存。离线时可点“体验模拟示例”或导入 UTF-8 XML。
2. **找到高峰。** 切换情绪趋势的条数与占比，点击情绪趋势或弹幕密度时间轴跳到附近的精彩片段。按情绪筛选带时间戳的弹幕原文。默认按 10 秒统计趋势，用 3 秒滑动窗口寻找互不重叠的高峰。
3. **查看讨论主题。** 点击共现网络节点筛选词对。同一对词在一条弹幕内重复出现只计一次。
4. **保存结果。** 在“最近分析”中按标题、BV 号或 UP 主搜索最近 50 条记录，按词典或本地 AI 筛选。单集 Excel 的视频概览包含时间轴分段、高峰窗口、片段数和摘要更新时间。词典报告含 8 张表，本地 AI 报告含 11 张表，旧版摘要仍可导出原有 4 张表。

## 技术栈

| 层级 | 主要技术 |
| --- | --- |
| 前端 | React 19、Vite 6、Axios、ECharts、Lucide |
| API | Python 3.11+、Django 5.2、django-cors-headers |
| 任务与缓存 | 本地线程池；生产环境 Celery + Redis |
| 数据处理 | Requests、BeautifulSoup、jieba、openpyxl、yt-dlp |
| 工程化 | Docker Compose、Nginx、Gunicorn、GitHub Actions、Ruff |

## 架构

```mermaid
flowchart LR
    Browser[React 工作台] -->|CSRF + JSON / 表单| Django[Django API]
    Django --> Task[(AnalysisTask)]
    Django --> Cache[(Redis / 本地缓存)]
    Django -->|开发环境| Pool[有界线程池]
    Django -->|生产环境| Celery[Celery Worker]
    Pool --> Bili[Bilibili 视频信息与弹幕接口]
    Celery --> Bili
    Pool --> DB[(SQLite / PostgreSQL)]
    Django --> DB
    Celery --> DB
    Django --> Export[Excel / 视频文件]
```

在线任务在后台获取视频信息与弹幕，XML 和模拟示例在本机直接分析。三种输入共用同一套分词、情绪分类、时间窗口和共现计算逻辑。

## 本地运行

### Windows 单端口预览

**使用 Windows 运行包**时，只需安装 Python 3.12 x64，完整解压后双击 `Start-Insights.cmd`。首次联网安装依赖，其后可离线分析模拟示例和 XML。双击 `Check-Insights.cmd` 自检，双击 `Install-Insights.cmd` 修复安装。详见[安装与升级](docs/windows-preview.md)。

**使用源码** 时，还需要 Node.js 20.17 以上版本和 npm。双击 `Install-Insights.cmd` 安装并构建，也可以在仓库根目录打开 PowerShell 手动执行以下命令。

```powershell
py -3.12 -m venv backend/.venv
& .\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
Push-Location frontend
npm.cmd ci
npm.cmd run build -- --mode localpreview
Pop-Location
.\Start-Insights.cmd
```

打开 [127.0.0.1:8765](http://127.0.0.1:8765/)。之后可以双击 `Start-Insights.cmd` 启动，双击 `Stop-Insights.cmd` 停止。修改前端后需重新以 `localpreview` 模式构建。预览使用独立的 SQLite 数据库，首次启动会自动迁移。

在已安装前端依赖的源码仓库里，运行 `python scripts/package_preview.py` 生成 `build/` 下的 Windows 运行包。脚本重新构建前端，只打包运行文件、示例 XML 和使用说明。运行 `python scripts/check_package.py <ZIP路径>` 验证解压、启动和关停。Windows 还会验证全新安装。详见[性能基准](docs/performance.md)。

### 前后端分开开发

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
.\start_project.bat
```

打开 [127.0.0.1:5173](http://127.0.0.1:5173/)，用 `stop_project.bat` 停止服务。已有环境升级时执行 `.\backend\.venv\Scripts\python.exe .\backend\manage.py migrate`。本地默认使用线程池，无需 Redis。合并视频音轨时需要 FFmpeg。

## Docker 运行

```powershell
Copy-Item .env.example .env
docker compose up --build
```

访问 `http://localhost:5173`。Compose 会启动 Nginx、Django/Gunicorn、Celery Worker、PostgreSQL 和 Redis。数据库与下载文件通过具名卷保存。

## API v1

所有写接口都启用 Django CSRF 防护。浏览器客户端先请求 `GET /api/v1/csrf/` 初始化 Cookie。

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/api/v1/health/` | 健康检查 |
| `POST` | `/api/v1/analyses/` | 创建分析任务 |
| `POST` | `/api/v1/analyses/local/` | 本地 XML 或模拟示例分析，表单提交，直接返回结果 |
| `GET` | `/api/v1/tasks/{uuid}/` | 查询任务状态与结果 |
| `GET` | `/api/v1/analyses/history/` | 查询最近分析 |
| `GET` | `/api/v1/analyses/{video_id}/` | 查询单次分析 |
| `POST` | `/api/v1/exports/` | 导出分析 Excel |
| `POST` | `/api/v1/downloads/` | 创建视频下载任务 |

下列请求会创建一个分析任务。

```json
{
  "url": "BV1qW4y1a7fU",
  "top_n": 20,
  "bucket_seconds": 10,
  "window_seconds": 3,
  "peak_count": 5
}
```

接口返回 HTTP 202 和任务 ID。任务从 `pending` 进入 `running`，最终为 `success` 或 `failed`。

## 配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DJANGO_DEBUG` | `true` | 生产环境必须设为 `false` |
| `DJANGO_SECRET_KEY` | 本地占位值 | 生产环境必须提供真实随机密钥 |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | 后端允许的 Host |
| `CORS_ALLOWED_ORIGINS` | 本地前端地址 | 允许访问 API 的前端来源 |
| `COOKIE_SECURE` | 跟随调试模式 | HTTPS 部署设为 `true` |
| `DJANGO_SECURE_SSL_REDIRECT` | `false` | 由应用强制跳转 HTTPS 时启用 |
| `TASK_EXECUTION_MODE` | `thread` | `thread`、`inline` 或 `celery` |
| `REDIS_URL` | 空 | Redis 缓存和 Celery 连接地址 |
| `BILIBILI_CACHE_TTL` | `600` | 抓取结果缓存秒数 |
| `MAX_BILIBILI_PAGE_MB` | `5` | 视频信息响应体积上限 |
| `MAX_DANMAKU_RESPONSE_MB` | `25` | 弹幕 XML 响应体积上限 |
| `ANALYSIS_RATE_LIMIT` | `10` | 单 IP 每分钟分析请求数 |
| `DOWNLOAD_RATE_LIMIT` | `3` | 单 IP 每分钟下载请求数 |
| `MAX_VIDEO_DOWNLOAD_MB` | `500` | 下载体积上限 |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | 前端 API 地址 |

需要登录态下载时，把 Netscape 格式 Cookie 保存为 `backend/cookie/cookie.txt`。该文件已被忽略，绝不能提交到 Git。

## 测试与质量检查

```powershell
.\backend\.venv\Scripts\ruff.exe check backend
.\backend\.venv\Scripts\python.exe .\backend\manage.py check
.\backend\.venv\Scripts\python.exe .\backend\manage.py test myapp

Set-Location .\frontend
npm run build
```

自动化测试使用本地样本和模拟响应，覆盖分 P 选择、缓存、412 暂停、XML 校验、时间窗口、CSRF、历史记录和 Excel 导出。[验收记录](docs/phase1.md#验收记录) 单独列出真实视频实测结果。

## 设计记录

完整的优化动机、方案选择、取舍和项目表达见 [docs/OPTIMIZATION_RATIONALE.md](docs/OPTIMIZATION_RATIONALE.md)。

## 合规说明

本项目用于学习和低频本地分析。工作台没有用户隔离，历史记录会保存部分弹幕原文，请勿直接对公网开放。请遵守 Bilibili 服务条款、robots 约定、版权规则及所在地法律法规，避免批量抓取、绕过访问控制或传播未获授权的内容。

前端最初基于 `react-landing-page-template` 改造，其 MIT 许可证保留在 `frontend/LICENSE`。

---

## English

**[Download Windows v1.2.0](https://github.com/burtshann/bili-danmaku-insight/releases/download/v1.2.0/Bili-Danmaku-Insight-1.2.0-windows.zip)** · [Release notes and checksums](https://github.com/burtshann/bili-danmaku-insight/releases/tag/v1.2.0) · [Installation and upgrades](docs/windows-preview.md)

**Multi-video and episode comparison** · Select 2–6 videos or episodes in “多视频对比” (Multi-video comparison), view individual and aggregate statistics, and export to Excel. [Walkthrough and measured results](docs/phase2.md)

**Fine-grained emotion recognition** · Select “本地 AI · 细粒度” (Local AI · Fine-grained) to view 11 specific emotion categories plus neutral and uncertain. Click the heatmap to locate time ranges, inspect reasons for uncertainty in highlights, and filter comments by behaviors such as questions or repeated phrases. An annotation sheet can be generated from exported Excel data to evaluate rule performance offline. [Model installation, metrics and annotation evaluation](docs/emotions.md) · [Cross-video sampling, thresholds and context experiments](docs/emotion-study.md)

Enter a Bilibili video URL or BV identifier to see when viewers post the most time-synced comments (danmaku), what they discuss, and which words frequently co-occur. You can also import a local danmaku XML file or explore 374 built-in simulated comments offline.

[Feature and technical guide (PDF, Chinese)](docs/bili-danmaku-insight-v1.2.0-guide-zh.pdf) · [Local operation and HTTP 412 troubleshooting](docs/phase1.md) · [Local acceptance tests and architecture](docs/preflight.md) · [Changelog](CHANGELOG.md) · [Sample XML](docs/sample-danmaku.xml)

### An analysis using real data

[Heima Programmer's introductory Python video · P1](https://www.bilibili.com/video/BV1qW4y1a7fU/) lasts 6 minutes and 54 seconds. This analysis received 1,200 valid comments. The busiest three-second interval occurred near the start, with 43 comments. “打卡” (check in) and “第一天” (first day) appeared together in 48 comments.

| Sentiment distribution and time trends | Frequent words and co-occurrence |
| --- | --- |
| ![P1 course comment statistics, sentiment shares and trends](docs/course-sentiment.jpg) | ![P1 course frequent words and co-occurrence network](docs/course-keywords.jpg) |

These screenshots come from a local run. Comment statistics only cover data returned by the API in that run; view counts are cumulative for the entire video. The three-class lexicon analysis in the screenshots assigns unrecognized expressions to neutral. Enabling the local model adds multi-label emotions and separately lists comments with insufficient evidence.

### Workflow

1. **Choose data.** Click “填入真实视频 · Python 导学” (Fill real video · Python introduction), then “开始分析” (Start analysis), or paste your own URL. Use `?p=2` to select episode 2; each episode is stored separately. Offline, select “体验模拟示例” (Try simulated example) or import UTF-8 XML.
2. **Find peaks.** Switch sentiment trends between counts and proportions. Click the sentiment or comment-density timeline to jump to nearby highlights. Filter timestamped original comments by sentiment. Trends use 10-second buckets by default; a three-second sliding window identifies non-overlapping peaks.
3. **Explore discussion topics.** Click a co-occurrence network node to filter word pairs. Each pair is counted only once per comment, even if repeated.
4. **Save results.** Search the latest 50 analyses by title, BV identifier or uploader under “最近分析” (Recent analyses); filter by lexicon or local AI. The single-episode Excel overview includes timeline buckets, peak windows, highlight counts and summary update time. Lexicon reports contain eight sheets and local AI reports eleven sheets; legacy summaries can still export their original four sheets.

### Technology stack

| Layer | Main technologies |
| --- | --- |
| Frontend | React 19, Vite 6, Axios, ECharts, Lucide |
| API | Python 3.11+, Django 5.2, django-cors-headers |
| Tasks and caching | Local thread pool; Celery + Redis in production |
| Data processing | Requests, BeautifulSoup, jieba, openpyxl, yt-dlp |
| Engineering | Docker Compose, Nginx, Gunicorn, GitHub Actions, Ruff |

### Architecture

```mermaid
flowchart LR
    Browser[React workbench] -->|CSRF + JSON / forms| Django[Django API]
    Django --> Task[(AnalysisTask)]
    Django --> Cache[(Redis / local cache)]
    Django -->|Development| Pool[Bounded thread pool]
    Django -->|Production| Celery[Celery Worker]
    Pool --> Bili[Bilibili video metadata and danmaku APIs]
    Celery --> Bili
    Pool --> DB[(SQLite / PostgreSQL)]
    Django --> DB
    Celery --> DB
    Django --> Export[Excel / video files]
```

Online tasks retrieve video metadata and danmaku in the background; XML files and simulated examples are analyzed directly on the local machine. All three input methods share the same tokenization, emotion classification, time-window and co-occurrence logic.

### Local operation

#### Windows single-port preview

**Using the Windows release package:** Install Python 3.12 x64, extract the complete package, and double-click `Start-Insights.cmd`. The first dependency installation needs internet access; simulated examples and XML can be analyzed offline afterward. Double-click `Check-Insights.cmd` for a self-check or `Install-Insights.cmd` to repair the installation. See [installation and upgrades](docs/windows-preview.md).

**Using source code:** Node.js 20.17 or later and npm are also required. Double-click `Install-Insights.cmd` to install and build, or run the following in PowerShell from the repository root.

```powershell
py -3.12 -m venv backend/.venv
& .\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
Push-Location frontend
npm.cmd ci
npm.cmd run build -- --mode localpreview
Pop-Location
.\Start-Insights.cmd
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/). For subsequent runs, double-click `Start-Insights.cmd` to start and `Stop-Insights.cmd` to stop. Rebuild in `localpreview` mode after frontend changes. The preview uses a separate SQLite database and applies migrations automatically on first launch.

In a source checkout with frontend dependencies installed, run `python scripts/package_preview.py` to generate the Windows package under `build/`. The script rebuilds the frontend and packages only runtime files, a sample XML and instructions. Run `python scripts/check_package.py <ZIP path>` to verify extraction, startup and shutdown. Windows also verifies a clean installation. See the [performance benchmarks](docs/performance.md).

#### Separate frontend and backend development

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
.\start_project.bat
```

Open [127.0.0.1:5173](http://127.0.0.1:5173/) and use `stop_project.bat` to stop services. For upgrades to an existing environment, run `.\backend\.venv\Scripts\python.exe .\backend\manage.py migrate`. The default local configuration uses a thread pool without Redis. FFmpeg is required when merging video and audio tracks.

### Docker operation

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Visit `http://localhost:5173`. Compose starts Nginx, Django/Gunicorn, a Celery worker, PostgreSQL and Redis. The database and downloaded files are persisted in named volumes.

### API v1

All write endpoints use Django CSRF protection. Browser clients first request `GET /api/v1/csrf/` to initialize the cookie.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health/` | Health check |
| `POST` | `/api/v1/analyses/` | Create an analysis task |
| `POST` | `/api/v1/analyses/local/` | Analyze local XML or simulated data using a form submission; returns results directly |
| `GET` | `/api/v1/tasks/{uuid}/` | Retrieve task status and results |
| `GET` | `/api/v1/analyses/history/` | Retrieve recent analyses |
| `GET` | `/api/v1/analyses/{video_id}/` | Retrieve one analysis |
| `POST` | `/api/v1/exports/` | Export analysis to Excel |
| `POST` | `/api/v1/downloads/` | Create a video download task |

The following request creates an analysis task:

```json
{
  "url": "BV1qW4y1a7fU",
  "top_n": 20,
  "bucket_seconds": 10,
  "window_seconds": 3,
  "peak_count": 5
}
```

The API returns HTTP 202 and a task ID. A task transitions from `pending` to `running`, ending in `success` or `failed`.

### Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `DJANGO_DEBUG` | `true` | Must be `false` in production |
| `DJANGO_SECRET_KEY` | Local placeholder | A real random secret must be supplied in production |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Allowed backend hosts |
| `CORS_ALLOWED_ORIGINS` | Local frontend address | Frontend origins allowed to access the API |
| `COOKIE_SECURE` | Follows debug mode | Set to `true` for HTTPS deployment |
| `DJANGO_SECURE_SSL_REDIRECT` | `false` | Enable when the application enforces HTTPS redirects |
| `TASK_EXECUTION_MODE` | `thread` | `thread`, `inline` or `celery` |
| `REDIS_URL` | Empty | Redis cache and Celery connection address |
| `BILIBILI_CACHE_TTL` | `600` | Cache lifetime for fetched results, in seconds |
| `MAX_BILIBILI_PAGE_MB` | `5` | Maximum video metadata response size |
| `MAX_DANMAKU_RESPONSE_MB` | `25` | Maximum danmaku XML response size |
| `ANALYSIS_RATE_LIMIT` | `10` | Analysis requests per minute per IP |
| `DOWNLOAD_RATE_LIMIT` | `3` | Download requests per minute per IP |
| `MAX_VIDEO_DOWNLOAD_MB` | `500` | Maximum download size |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Frontend API address |

For downloads requiring authentication, save a Netscape-format cookie to `backend/cookie/cookie.txt`. This file is ignored and must never be committed to Git.

### Tests and quality checks

```powershell
.\backend\.venv\Scripts\ruff.exe check backend
.\backend\.venv\Scripts\python.exe .\backend\manage.py check
.\backend\.venv\Scripts\python.exe .\backend\manage.py test myapp

Set-Location .\frontend
npm run build
```

Automated tests use local samples and mocked responses, covering episode selection, caching, HTTP 412 pauses, XML validation, time windows, CSRF, history and Excel exports. [Acceptance test records](docs/phase1.md#验收记录) list real-video measurements separately.

### Design notes

For detailed optimization motivations, design choices, trade-offs and project documentation, see [docs/OPTIMIZATION_RATIONALE.md](docs/OPTIMIZATION_RATIONALE.md).

### Responsible use

This project is intended for learning and low-frequency local analysis. The workbench does not isolate users, and analysis history stores some original comments; do not expose it directly to the public internet. Respect Bilibili's terms of service, robots directives, copyright rules and local laws. Avoid bulk scraping, bypassing access controls or distributing unauthorized content.

The frontend was originally adapted from `react-landing-page-template`. Its MIT licence is retained in `frontend/LICENSE`.
