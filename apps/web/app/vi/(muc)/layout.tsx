import type { ReactNode } from "react";
import { WalletNav } from "@/components/WalletNav";

export default function WalletLayout({ children }: { children: ReactNode }) {
  return <main className="wrap page vs"><WalletNav /><div className="vs-main">{children}</div></main>;
}
