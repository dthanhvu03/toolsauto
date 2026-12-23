import type { Metadata } from "next";
import { GuView, guState } from "@/components/GuView";

export const dynamic = "force-dynamic";
type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };
export const metadata: Metadata = { title: "Chọn gu của bạn", description: "Bánh bèo, sexy, vintage, street, công sở… chọn gu, web gom món đánh giá tốt trên Shopee, TikTok Shop kèm hoàn tiền.",
  alternates: { canonical: "/danh-muc/gu" } };

export default async function GuPage({ searchParams }: Props) {
  return <GuView s={guState(await searchParams)} />;
}
