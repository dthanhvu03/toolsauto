import Link from "next/link";

export default function DealGone() {
  return (
    <main className="wrap page">
      <section className="how"><div><h2>Deal này đã hết</h2><p>Giá đã lên lại hoặc món không còn trong danh sách hôm nay.</p></div>
        <ol><li><Link href="/">Xem deal hôm nay</Link></li><li><Link href="/flash-sale">Xem Flash Sale</Link></li></ol></section>
    </main>
  );
}
