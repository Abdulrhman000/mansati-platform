/** تنزيل ملف يعيده الخادم باسمه. لا رابط مباشر: المسار ``POST`` برمز CSRF. */
import { download } from "../api/client";

const NAME = /filename="([^"]+)"/;

export async function saveFile(path: string, body: unknown, fallback: string): Promise<string> {
  const response = await download(path, body);
  const name = NAME.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ?? fallback;
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  // بعد أن يبدأ المتصفح القراءة.
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return name;
}
