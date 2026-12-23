"""Comment khi bài nói về AI, và xin phép quảng cáo khi bài đông người tương tác."""

from toolsauto.features.threads.growth.acquisition import mentions_ai, qualify_engagement_reply
from toolsauto.features.threads.growth.scanner import high_engagement


def test_ai_topic_does_not_match_the_vietnamese_pronoun():
    assert mentions_ai("CapCut không xuất được video")
    assert mentions_ai("đang dùng chatgpt để viết")
    assert mentions_ai("làm video bằng AI thấy mượt")
    assert not mentions_ai("ai biết mua áo ở đâu không")


def test_high_engagement_uses_likes_and_replies():
    assert high_engagement(80, 0, 0)
    assert high_engagement(0, 30, 0)
    assert not high_engagement(10, 2, 0)


def test_permission_comment_is_allowed_without_a_link():
    text = "Clip này xem cuốn thật. Cho mình xin phép quảng cáo một câu được không, không tiện thì thôi nha"
    assert qualify_engagement_reply(text).eligible
    assert not qualify_engagement_reply("Vào shop mua ngay https://t.me/aipass_shop_bot nha").eligible
