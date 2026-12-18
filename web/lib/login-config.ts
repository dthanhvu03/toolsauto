import { getHome } from "./api";

/** Client ID Google (công khai) và tên bot Telegram cho nút đăng nhập. Thiếu Client ID thì ẩn nút Google. */
export async function loginConfig(): Promise<{ googleClientId: string; telegramBot: string; botUrl: string }> {
  const home = await getHome();
  const botUrl = home?.cashbot_url ?? "";
  const telegramBot = botUrl.match(/t\.me\/([A-Za-z0-9_]{5,32})/)?.[1] ?? "";
  return { googleClientId: process.env.WEB_GOOGLE_CLIENT_ID || "", telegramBot, botUrl };
}
