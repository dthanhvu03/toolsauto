"use client";
// Khung chung cũng hỏng: trang này thay cả <html>.
import { Broken } from "@/components/Broken";
import "./globals.css";

export default function GlobalError({ error }: { error: Error }) {
  return <html lang="vi"><body><Broken error={error} /></body></html>;
}
