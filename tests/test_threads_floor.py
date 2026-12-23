"""Khớp món và câu reply của agent Threads chạy liên tục."""

from toolsauto.features.threads.growth.floor_agent import Offer, match_offer, reply_text, vnd


def _offer(product_id, name, price, cost, key):
    return Offer(product_id, name, price, cost, 10, key)


def test_vnd_uses_dot_thousands():
    assert vnd(5300) == "5.300đ"
    assert vnd(15000) == "15.000đ"


def test_capcut_pain_matches_seven_day_offer():
    offers = [
        _offer(27, "Capcut Pro 7D (BHF)", 5300, 4900, "capcut"),
        _offer(9, "Slot Canva Pro 1 Tháng BHF", 1100, 980, "canva"),
    ]
    content = "Mình xuất video CapCut cứ bị báo Pro, khó chịu quá"
    offer = match_offer(content, offers)
    assert offer.product_id == 27
    text = reply_text(content, offer)
    assert "5.300đ" in text
    assert "Capcut Pro 7D (BHF)" in text
    assert "t.me/aipass_shop_bot" in text


def test_longer_capcut_ask_says_seven_day_is_what_we_can_send():
    offer = _offer(27, "Capcut Pro 7D (BHF)", 5300, 4900, "capcut")
    text = reply_text("Mình cần CapCut Pro 30 ngày, gói tháng mắc quá", offer)
    assert "7 ngày" in text
    assert "5.300đ" in text


def test_ignores_post_without_a_known_product():
    offers = [_offer(27, "Capcut Pro 7D (BHF)", 5300, 4900, "capcut")]
    assert match_offer("Mình đói quá, ai cho xin bữa cơm", offers) is None


def test_ai_must_clear_the_buyer_bar_before_a_reply_is_kept():
    from toolsauto.features.threads.growth.floor_agent import parse_judgment

    offers = [_offer(27, "Capcut Pro 7D (BHF)", 5300, 4900, "capcut")]
    assert parse_judgment('{"reply": false, "buy_score": 10, "reason": "người mẫu"}', offers) is None
    assert parse_judgment(
        '{"reply": true, "buy_score": 40, "product_id": 27, "reason": "chưa chắc", "reply_text": "Mình thấy khúc này kẹt thật"}',
        offers,
    ) is None
    assert parse_judgment(
        '{"reply": true, "buy_score": 88, "product_id": 99, "reason": "món lạ", "reply_text": "Mình thấy khúc này kẹt thật"}',
        offers,
    ) is None
    kept = parse_judgment(
        '{"reply": true, "buy_score": 88, "product_id": 27, "reason": "đang bị chặn xuất", "reply_text": "Đúng khúc xuất bị chặn là cụt hứng"}',
        offers,
    )
    assert kept is not None
    assert kept.score == 88
    assert "5.300đ" in kept.reply
    assert "Capcut Pro 7D (BHF)" in kept.reply
    assert "t.me/aipass_shop_bot" in kept.reply


def test_keyword_alone_is_not_a_buyer():
    offers = [
        _offer(27, "Capcut Pro 7D (BHF)", 5300, 4900, "capcut"),
        _offer(4, "Muse AI 2B Tokens (NW)", 5300, 4900, "muse"),
        _offer(8, "Slot Microsoft Office 365 12 tháng BHF", 79000, 73500, "office"),
        _offer(3, "100$ API Claude 30D (FW)", 52000, 48020, "claude"),
        _offer(5, "Số Verify Chat GPT Codex", 5300, 4900, "gpt"),
    ]
    assert match_offer("Need muse for hairdo course, collab/job dm ig", offers) is None
    assert match_offer("Áo Muse sale Black friday cho các ty nha", offers) is None
    assert match_offer("Laptop em được tặng kèm bàn office, mở word không lên", offers) is None
    assert match_offer("Chấm điểm 5 con AI: Gemini 9, Claude 2", offers) is None
    assert match_offer("Sản xuất Media: edit video CapCut, tuyển người đăng bài", offers) is None
    assert match_offer("mua chatgpt plus chưa chị", offers) is None
