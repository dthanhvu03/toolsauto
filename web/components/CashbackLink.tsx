// PLAN-242: nút «Mua có hoàn» trên mọi trang. Bấm → CashbackSheet (ở layout) tạo link ngay trên web, không qua bot.
// href là đường dự phòng khi chưa có JavaScript / mở tab mới: /vi tự điền link, chưa đăng nhập thì hiện nút đăng nhập.
export const shopeeLink = (shop: number, item: number) => `https://shopee.vn/product/${shop}/${item}`;
export const tiktokLink = (id: string) => `https://shop.tiktok.com/view/product/${id}`;

export function CashbackLink({ link, className, children }: { link: string; className: string; children: React.ReactNode }) {
  return <a className={className} href={`/vi?link=${encodeURIComponent(link)}`} data-cashback={link} rel="nofollow">{children}</a>;
}
