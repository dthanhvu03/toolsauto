// Thông báo đẩy của ví (đơn ghi nhận, tiền vào ví). Dùng chung một đăng ký trình duyệt với «báo mã» (voucherPush),
// nên tắt cái này không được huỷ đăng ký khi báo mã còn bật.
import { track } from "./track";
import { b64ToBytes, current as voucherState, type PushState } from "./voucherPush";

const KEY = "md_bao_vi"; // địa chỉ đăng ký đã bật báo ví trên máy này

async function post(body: unknown): Promise<boolean> {
  const res = await fetch("/api/tai-khoan/thong-bao", { method: "POST", headers: { "content-type": "application/json" },
    credentials: "same-origin", body: JSON.stringify(body) }).catch(() => null);
  return Boolean(res?.ok);
}
const mark = (v: string) => { try { if (v) localStorage.setItem(KEY, v); else localStorage.removeItem(KEY); } catch { /* chế độ riêng tư */ } };
const marked = () => { try { return localStorage.getItem(KEY) ?? ""; } catch { return ""; } };
const subscription = async () => (await navigator.serviceWorker?.getRegistration())?.pushManager.getSubscription();

/** `voucher`: trạng thái báo mã vừa hỏi. Máy bật ví từ trước bản này chưa có dấu: có đăng ký mà báo mã tắt thì là của ví. */
export async function current(voucher: PushState): Promise<PushState> {
  if (voucher !== "on" && voucher !== "off") return voucher;
  const sub = await subscription();
  return sub && (marked() === sub.endpoint || voucher === "off") ? "on" : "off";
}

export async function turnOn(vapidKey: string): Promise<PushState> {
  try {
    const perm = await Notification.requestPermission();
    if (perm !== "granted") return perm === "denied" ? "denied" : "off";
    const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(() => navigator.serviceWorker.ready);
    const sub = (await reg.pushManager.getSubscription())
      ?? await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(vapidKey) });
    if (!(await post({ action: "on", subscription: sub.toJSON() }))) return "off";
    mark(sub.endpoint);
    track("push_on");
    return "on";
  } catch { return "off"; }
}

export async function turnOff(): Promise<PushState> {
  const sub = await subscription();
  if (sub) {
    const told = await post({ action: "off", endpoint: sub.endpoint });
    // Máy chủ chưa nhận lệnh tắt, hoặc không còn ai dùng đăng ký này → huỷ hẳn để máy không nhận tin ví nữa.
    if (!told || (await voucherState()) !== "on") await sub.unsubscribe().catch(() => null);
  }
  mark("");
  return "off";
}
