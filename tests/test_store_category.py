"""Shop chia danh mục: khách chọn nhóm rồi mới chọn món; shop ít món thì vẫn hiện thẳng danh sách."""
from store import messages as msg
from tests.test_store_bot import BUYER, _click, bot, repo  # noqa: F401

NAMES = ["Chat GPT Plus", "Số Verify Chat GPT Codex", "100$ API Claude 30D (FW)", "Claude Pro chính chủ", "CDK Gemini Pro 3M",
         "MUSE AI 4B TOKENS (BH 6H)", "Capcut Pro 30D", "Hotmail Trusted (Graph API)", "NordVPN (7 Days)", "Máy bay giấy"]


def _buttons(telegram):
    return [b for row in telegram.edits[-1][3]["inline_keyboard"] for b in row]


def test_category_of_real_names():
    expect = {"Veo3 45K Credits": "video", "Slot Canva Pro": "design", "Outlook OAuth2 (Graph/IMAP/POP3)": "mail",
              "Gmail New US - 2FA": "mail", "Dola Cookie | Facebook": "ai", "Admin Microsoft Office 365": "office",
              "Link Gemini AI Plus 12 tháng (KBH)": "gemini", "Grok + Cursor Premium": "ai", "Lạ": "other"}
    assert {n: msg.category_of(n).key for n in expect} == expect


def test_shop_groups_then_products_then_back(bot, repo):  # noqa: F811
    store, telegram = bot
    for i, name in enumerate(NAMES):
        ident = repo.add_product(name, 10_000 + i)
        if name != "Chat GPT Plus":
            repo.add_stock(ident, ["x"])
    store.handle_update(_click(BUYER, "shop"))
    cats = {b["callback_data"]: b["text"] for b in _buttons(telegram)}
    assert "các nhóm" in telegram.edits[-1][2] and not any(k.startswith("p:") for k in cats)
    assert cats["cat:gpt"].endswith("ChatGPT & Codex · 1")  # món hết hàng không tính
    assert cats["cat:claude"].endswith("· 1") and cats["cat:api_claude"].endswith("· 1") and "cat:other" in cats and "cat:office" not in cats

    seen = []
    for key in [k for k in cats if k.startswith("cat:")]:
        store.handle_update(_click(BUYER, key))
        if f"{key}:o" in [b["callback_data"] for b in _buttons(telegram)]:  # món hết hàng nằm sau nút riêng
            seen += [b["callback_data"] for b in _buttons(telegram) if b["callback_data"].startswith("p:")]
            store.handle_update(_click(BUYER, f"{key}:o"))
        seen += [b["callback_data"] for b in _buttons(telegram) if b["callback_data"].startswith("p:")]
    assert sorted(seen) == sorted(f"p:{p.id}" for p in repo.list_products())  # không rơi món, không lặp

    store.handle_update(_click(BUYER, "cat:gpt"))
    items = [b for b in _buttons(telegram) if b["callback_data"].startswith("p:")]
    assert not any("hết hàng" in b["text"] for b in items)
    store.handle_update(_click(BUYER, items[0]["callback_data"]))
    assert "cat:gpt" in [b["callback_data"] for b in _buttons(telegram)]
    store.handle_update(_click(BUYER, "cat:office"))  # nhóm trống / nút cũ → về danh sách nhóm
    assert "các nhóm" in telegram.edits[-1][2]


def test_small_shop_stays_flat(bot, repo):  # noqa: F811
    store, telegram = bot
    ident = repo.add_product("Chat GPT Plus", 5_000)
    repo.add_product("NordVPN", 5_000)
    store.handle_update(_click(BUYER, "shop"))
    assert f"p:{ident}" in [b["callback_data"] for b in _buttons(telegram)]


def test_facebook_page_has_own_group():
    assert msg.category_of("Page Facebook bật kiếm tiền nội dung (trọn gói Payout)").key == "facebook"
    assert msg.category_of("Dola Cookie | Facebook").key == "ai"
