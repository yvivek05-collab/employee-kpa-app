import { api } from "./client";
export async function download(url: string, filename: string, params?: Record<string, unknown>, body?: unknown) {
  const response = body === undefined
    ? await api.get(url, { responseType: "blob", params })
    : await api.post(url, body, { responseType: "blob", params });
  const link = document.createElement("a");
  const object = URL.createObjectURL(response.data);
  link.href = object;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(object), 1000);
}
