import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { GuView, guState } from "@/components/GuView";
import { guBySlug } from "@/lib/gu-list";

export const dynamic = "force-dynamic";
type Props = { params: Promise<{ gu: string }>; searchParams: Promise<Record<string, string | string[] | undefined>> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const gu = guBySlug((await params).gu);
  if (!gu) return { title: "Không có gu này", robots: { index: false } };
  return { title: `Gu ${gu.label}: món đánh giá tốt trên Shopee, TikTok Shop`, description: `${gu.label}: ${gu.hint.toLowerCase()}. Món bán chạy, đánh giá tốt, mua có hoàn tiền.`,
    alternates: { canonical: `/danh-muc/gu/${gu.slug}` } };
}

export default async function OneGuPage({ params, searchParams }: Props) {
  const { gu } = await params;
  if (!guBySlug(gu)) notFound();
  return <GuView s={guState(await searchParams, gu)} />;
}
