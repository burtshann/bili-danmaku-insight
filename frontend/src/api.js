import axios from "axios";

const baseURL =
  import.meta.env.MODE === "localpreview"
    ? ""
    : (import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000");

const client = axios.create({
  baseURL,
  withCredentials: true,
  xsrfCookieName: "csrftoken",
  xsrfHeaderName: "X-CSRFToken",
  withXSRFToken: true,
  timeout: 30_000,
});

export async function hasEmotionModel() {
  return Boolean((await client.get("/api/v1/health/")).data.emotion_available);
}

async function ensureCsrf() {
  // Cookies can expire or be cleared while this tab stays open.
  if (!document.cookie.split(";").some((part) => part.trim().startsWith("csrftoken="))) {
    await client.get("/api/v1/csrf/");
  }
}

export async function createAnalysis(payload) {
  await ensureCsrf();
  return (await client.post("/api/v1/analyses/", payload)).data.task;
}

export async function getParts(url) {
  await ensureCsrf();
  return (await client.post("/api/v1/videos/parts/", { url })).data;
}

export async function compareVideos(ids) {
  await ensureCsrf();
  return (await client.post("/api/v1/comparisons/", { ids })).data;
}

export async function exportComparison(rows) {
  await ensureCsrf();
  try {
    const { data } = await client.post(
      "/api/v1/comparisons/",
      {
        ids: rows.map((r) => r.id),
        versions: rows.map((r) => r.updated_at),
        export: true,
      },
      { responseType: "blob" },
    );
    const link = document.createElement("a");
    link.href = URL.createObjectURL(data);
    link.download = "danmaku-comparison.xlsx";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  } catch (error) {
    if (error.response?.data instanceof Blob) {
      const raw = await error.response.data.text();
      let message;
      try {
        message = JSON.parse(raw).error;
      } catch {
        message = "导出失败，请稍后重试";
      }
      throw new Error(message);
    }
    throw error;
  }
}

export async function getTask(taskId) {
  return (await client.get(`/api/v1/tasks/${taskId}/`)).data.task;
}

export async function getHistory(limit = 12) {
  return (await client.get("/api/v1/analyses/history/", { params: { limit, compact: 1 } })).data
    .items;
}

export async function getAnalysis(id) {
  return (await client.get(`/api/v1/analyses/${id}/`)).data;
}

export async function analyzeLocal(options, xml) {
  await ensureCsrf();
  const data = new FormData();
  for (const [key, value] of Object.entries(options)) data.append(key, String(value));
  if (xml) data.append("xml", xml);
  else data.append("example", "1");
  return (await client.post("/api/v1/analyses/local/", data, { timeout: 90000 })).data;
}

export async function createExport(videoId) {
  await ensureCsrf();
  return (await client.post("/api/v1/exports/", { video_id: videoId })).data.export;
}

export async function createDownload(url) {
  await ensureCsrf();
  return (await client.post("/api/v1/downloads/", { url })).data.task;
}

export function resolveAssetUrl(path) {
  if (!path) return "";
  return new URL(path, baseURL || window.location.origin).toString();
}

export function getErrorMessage(error) {
  if (error?.response?.data?.error) return error.response.data.error;
  if (error?.code === "ECONNABORTED" || error?.code === "ETIMEDOUT")
    return "请求超时，分析可能仍在运行，请稍后刷新最近分析。";
  if (error?.code === "ERR_NETWORK")
    return "无法连接分析服务，请检查后端是否启动以及网络连接。";
  if (error?.response?.status === 403)
    return "请求验证失败，请刷新页面后重试。";
  return error?.message || "请求失败，请稍后重试";
}
