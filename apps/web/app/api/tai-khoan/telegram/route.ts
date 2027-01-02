// Đăng nhập Telegram. {step: "start" | "wait"}: mở app Telegram / quét QR (PLAN-290). Không có step: dữ liệu nút chính thức đã ký.
// Dùng chung một đường vì Cloudflare chặn 403 đường /api/ lạ.
import { login, telegramApp } from "@/lib/login-route";
export const dynamic = "force-dynamic";
export const POST = async (request: Request) => (await telegramApp(request.clone())) ?? login(request, "/auth/telegram", 1024);
