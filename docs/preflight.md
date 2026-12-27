# 1.2.0 开发版验收指南

面向本机单用户使用。以下列出复现步骤和预期值，实际通过情况以对应提交的测试记录为准。

## 数据如何流转

```mermaid
flowchart TD
    UI[React 工作台] --> API[Django API]
    API -->|BV 号或分 P| Q[后台任务]
    Q --> B[视频信息和当次取得的弹幕]
    API -->|示例或 XML| L[本地校验与解析]
    B --> A[分词、时间轴、高峰与词典分析]
    L --> A
    A -->|可选| E[本机 ONNX 多标签推理]
    E --> S[(视频与分析摘要)]
    A --> S
    S --> H[历史与多视频对比]
    S --> X[单项 Excel]
    H --> Y[对比 Excel]
```

视频信息和摘要一起写入。保存摘要失败时，原有视频信息也会回滚。同一分集再次分析会更新摘要，保留旧结果请先导出。

## 五分钟离线检查

按 [README 的单端口预览步骤](../README.md#windows-单端口预览) 安装并构建。Windows 上双击 `Start-Insights.cmd`，打开 [本机工作台](http://127.0.0.1:8765/)。启动后可按以下步骤离线验收。

| 操作 | 预期结果 |
| --- | --- |
| 未安装模型时打开页面 | 词典模式可用，细粒度按钮禁用 |
| 体验模拟示例，点击第二个高峰 | 共 374 条弹幕，默认列出 5 个高峰，可查看所选片段原文 |
| 词典模式导出 Excel | 8 张表，视频概览的本次分析弹幕数为 374 |
| 导入只含 `<i/>` 的 XML | 解释没有有效弹幕，并保留当前结果 |
| 导入 [示例 XML](sample-danmaku.xml) | 新增 12 条弹幕的记录 |
| 对比最近两项，导出对比报告 | 2 项合计 386 条，3 张表，选中项汇总 B2 为 386 |
| 双击 `Stop-Insights.cmd`，再次启动 | 第一次停止后端口可用，再次启动仍有预览历史 |

若已有历史，请先连续分析模拟示例和示例 XML。工作表数量按词典模式的新分析计算。参见[多视频对比](phase2.md)和[细粒度情绪说明](emotions.md)。

## Windows 双端口开发环境

运行 `scripts/setup.ps1` 后，使用 `start_project.bat` 和 `stop_project.bat`。启动前检查 8000 和 5173 端口，等待 Django 健康检查和 Vite 首页就绪。停止脚本核对项目路径和启动参数。Vite 还会在本地依赖目录记录进程号和创建时间，防止进程号被复用时误停其他应用。升级前启动的旧服务如仍占用端口，请在原来的终端中关闭，避免误停其他应用。单端口预览仍使用独立的两个 `.cmd` 脚本。

## 自动检查

在仓库根目录使用已激活的 Python 3.12 虚拟环境和 Node.js 20.19，确保本机 8765 端口空闲。以下命令使用 Bash。首次安装依赖与 Chromium 需要联网。

```bash
python -m pip install -r backend/requirements-dev.txt
ruff check backend
(
  set -e
  cd backend
  python manage.py check
  python manage.py makemigrations --check --dry-run
  TASK_EXECUTION_MODE=inline python manage.py test myapp
  TASK_EXECUTION_MODE=thread python manage.py test myapp
)
(
  set -e
  cd frontend
  npm ci
  npm run build
  npm run build -- --mode localpreview
)
python -m pip install playwright==1.55.0
python -m playwright install chromium
python scripts/check_preview.py --screenshots preview-images
```

浏览器脚本在临时目录启动独立的 SQLite 预览，分别在默认和减少动态效果两种设置下检查 Cookie 清除后的请求、两份 Excel 的内容，以及 320、390、768、1280 像素宽度下的页面溢出。省略 `--screenshots preview-images` 可跳过截图。截图只使用仓库示例。

## 本地模型验收

默认回归只检查未安装模型时的词典模式。按[模型安装步骤](emotions.md#本机使用)准备好本地权重后，在同一个 Python 环境中运行以下命令。

```bash
python scripts/check_preview.py --with-model --screenshots preview-images-fine
```

脚本把已安装的四个模型文件复制到临时目录，退出时清理副本。可用 `--chromium /usr/bin/chromium` 指定已有的浏览器。模型缺失、推理降级或统计方法与预期不符都会使检查失败。

用内置示例和示例 XML 验证 11 类具体情绪、中性和待判断的展示，以及热力图选中时段和峰值定位。单集 Excel 应有 11 张表，各类分时计数之和应与该类总数相同。对比报告应有 4 张表，并包含同一统计方法的合计。

本版本暂缓真实弹幕的人工标注。上述检查验证推理、显示和导出的一致性，无法据此推算真实弹幕上的准确率或 F1。

## 解释结果时的边界

- 新分析会合并大小写和全角变体，如 Python、PYTHON、Ｐｙｔｈｏｎ。词频按出现次数统计，共现按同一条弹幕中的不同词对计数。历史结果需要重新分析才能使用新分词。
- 词典模式始终保留三分类。可选模型每批上限为 5,000 条，超过时显示提示并保留词典统计。每个高峰最多保存 100 条样例，条数统计仍涵盖整段。
- 自动测试验证流程和计数。判断模型在真实弹幕上的准确率还需独立人工标注。在线取数受平台限制，参考 [412 排查](phase1.md)。
- 本机预览包含历史记录、片段原文与导出文件，限本人使用。请勿把预览服务直接暴露到公网。
