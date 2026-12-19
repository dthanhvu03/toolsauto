// Lưu ý trước khi mua có hoàn tiền: cùng quy tắc của bot (cashback_bot/messages.py BUY_RULE, CART_RULE, ITEM_RULE, VOUCHER_RULE).
import { Icon } from "./Icon";

export function BuyNotes() {
  return (
    <aside className="buy-notes" aria-label="Lưu ý trước khi mua">
      <p><Icon name="shield" size={17} /><b>Lưu ý trước khi mua có hoàn tiền</b></p>
      <ul>
        <li>Bấm «Mua có hoàn tiền» rồi đặt hàng bằng link bot gửi. Mua thẳng trong app sẽ không được hoàn.</li>
        <li>Món đã có trong giỏ: xoá đi rồi mở lại bằng link của bot.</li>
        <li>Mua đúng món trong link. Không bấm sang quảng cáo, livestream hay link khác trước khi đặt.</li>
        <li>Dùng voucher, xu hoặc mua lúc giảm giá thì số hoàn giảm theo.</li>
      </ul>
    </aside>
  );
}
