// PLAN-242: nút mua của mọi trang. Món có hoàn chỉ có MỘT nút «Mua có hoàn» (chủ bot 20/12: có hoàn ngay trên web thì nút
// mua không hoàn là thừa). Bấm → CashbackSheet (ở layout) tạo link ngay trên web, không qua bot.
// href là đường dự phòng khi chưa có JavaScript / mở tab mới: /vi tự điền link, chưa đăng nhập thì hiện nút đăng nhập.
export const shopeeLink = (shop: number, item: number) => `https://shopee.vn/product/${shop}/${item}`;
export const tiktokLink = (id: string) => `https://shop.tiktok.com/view/product/${id}`;

/** `direct`: link mua không hoàn, chỉ hiện trong tờ cho khách không muốn đăng nhập hoặc khi chưa tạo được link. */
/** `amount`: số hoàn dự kiến («≈26K»), nhắc lại ở màn đăng nhập. */
type Props = { link: string; direct?: string; className?: string; children: React.ReactNode; hidden?: boolean; amount?: string };

export function CashbackLink({ link, direct, className, children, hidden, amount }: Props) {
  return <a className={className} href={`/vi?link=${encodeURIComponent(link)}`} data-cashback={link} data-direct={direct || undefined} data-amount={amount || undefined}
    rel="nofollow" {...(hidden ? { tabIndex: -1, "aria-hidden": true } : {})}>{children}</a>;
}

/** Món có hoàn (`cash`) → tờ «Mua có hoàn»; không có hoàn → mở thẳng sàn. `hidden`: ảnh món (trùng với nút bên dưới). */
export function BuyLink({ cash, link, direct, className, children, hidden, amount }: Props & { cash: boolean; direct: string }) {
  if (cash) return <CashbackLink {...{ link, direct, className, hidden, amount }}>{children}</CashbackLink>;
  return <a className={className} href={direct} target="_blank" rel="nofollow sponsored noopener"
    {...(hidden ? { tabIndex: -1, "aria-hidden": true } : {})}>{children}</a>;
}
