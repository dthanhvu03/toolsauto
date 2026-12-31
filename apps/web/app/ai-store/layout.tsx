import { Toasts } from "@/components/Toasts";

export default function AiStoreLayout({ children }: { children: React.ReactNode }) {
  return <>{children}<Toasts /></>;
}
