import { login } from "@/lib/login-route";
export const dynamic = "force-dynamic";
export const POST = (request: Request) => login(request, "/auth/telegram", 1024);
