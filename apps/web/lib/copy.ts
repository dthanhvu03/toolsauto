/** Chép ngay trong lượt bấm (không chờ): dùng khi bấm xong là rời trang, vì lúc đó `navigator.clipboard` bị chặn. */
export function copyNow(text: string): boolean {
  const box = document.createElement("textarea");
  box.value = text; box.style.cssText = "position:fixed;top:0;opacity:0;font-size:16px"; box.readOnly = true;
  document.body.append(box); box.select(); box.setSelectionRange(0, text.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { /* không chép được */ }
  box.remove();
  return ok;
}

export async function copy(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* trình duyệt trong app hay chặn → cách cũ */ }
  return copyNow(text);
}
