# Bili Danmaku Insight v1.2.0 Windows 运行包

适用于 Windows 10/11 x64。本包包含构建好的前端，不需要安装 Node.js。

## 第一次启动

1. 安装 Python 3.12 x64，在安装器中选中 Add Python to PATH。
2. 将 ZIP 完整解压到可写、路径较短的目录。请勿在压缩包中直接运行。
3. 双击 Start-Insights.cmd。首次启动联网安装 Python 依赖，完成后自动打开 http://127.0.0.1:8765/ 。请保持服务窗口打开。
4. 点击“体验模拟示例”，或导入 docs 目录中的 sample-danmaku.xml。安装完毕后这两项可以离线使用。
5. 用同一文件夹中的 Stop-Insights.cmd 停止。下次直接双击 Start-Insights.cmd。

## 自检与修复

- Check-Insights.cmd 检查依赖、前端构建、写入权限、端口、FFmpeg 及可选模型。缺少 FFmpeg 时仍能分析弹幕，部分视频不能合并音轨。
- 安装中断或依赖损坏时，关闭预览，双击 Install-Insights.cmd 重试。若 8765 已被占用，请先关闭原预览或检查占用程序。
- 数据库位于 backend/preview.sqlite3，导出文件位于 backend/download。它们可能含弹幕原文，请妥善保存。升级前先关闭服务并备份这些数据。新版本解压到新目录，只复制数据库和所需导出文件，不复制 .venv。
- 仅供本机个人使用。不要对公网开放预览端口。仅分析有权使用的数据。在线分析受平台访问限制，统计只覆盖当次取得的弹幕。

## 可选本地 AI

默认使用词典。若需启用细粒度情绪，先完成一次启动，再停止服务。在解压后的目录中打开 PowerShell，依次执行以下命令。首次需要联网下载模型文件约 303 MB。

```powershell
& .\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-emotion.txt
& .\backend\.venv\Scripts\python.exe backend/setup_emotion.py
.\Check-Insights.cmd
```

重新启动后选择“本地 AI · 细粒度”。11 类具体情绪可以同时命中，另列中性和待判断。统计结果用于辅助查找片段，当前版本未进行真实弹幕人工标注验证。
