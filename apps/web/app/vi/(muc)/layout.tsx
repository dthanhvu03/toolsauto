import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { Toasts } from "@/components/Toasts";
import { WalletNav } from "@/components/WalletNav";
import { session } from "@/lib/account";

// Các trang con có khung chờ (loading.tsx) nên phần chưa đăng nhập phải chặn từ đây, khỏi hiện khung rồi mới chuyển.
export default async function WalletLayout({ children }: { children: ReactNode }) {
  if (!(await session())) redirect("/vi");
  return <main className="wrap page vs"><WalletNav /><div className="vs-main">{children}</div><Toasts /></main>;
}
