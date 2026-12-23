// Link đăng nhập một lần bot Zalo gửi: trang /dang-nhap/zalo bấm nút mới POST tới đây (xem trước link không làm mất link).
import { login } from "@/lib/login-route";
export const dynamic = "force-dynamic";
export const POST = (request: Request) => login(request, "/auth/link", 256);
