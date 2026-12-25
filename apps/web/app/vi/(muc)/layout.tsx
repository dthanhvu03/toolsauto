import type { ReactNode } from "react";
import { Toasts } from "@/components/Toasts";
import { WalletNav } from "@/components/WalletNav";

export default function WalletLayout({ children }: { children: ReactNode }) {
  return <main className="wrap page vs"><WalletNav /><div className="vs-main">{children}</div><Toasts /></main>;
}
