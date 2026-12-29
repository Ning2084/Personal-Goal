from datetime import date, datetime
from zoneinfo import ZoneInfo

from goalos.services.occasion import should_remind_on

TZ = ZoneInfo("Asia/Shanghai")


def _dt(y, m, d, h=8):
    return datetime(y, m, d, h, tzinfo=TZ)


def test_long_trip_silent_until_week_before():
    depart = _dt(2027, 3, 1)
    ret = _dt(2027, 3, 12, 18)
    assert should_remind_on(depart, ret, _dt(2027, 2, 1)) is False
    assert should_remind_on(depart, ret, _dt(2027, 2, 22)) is False
    assert should_remind_on(depart, ret, _dt(2027, 2, 23)) is True
    assert should_remind_on(depart, ret, depart) is True
    assert should_remind_on(depart, ret, _dt(2027, 3, 2)) is False


def test_short_trip_reminds_actual_days():
    depart = _dt(2027, 1, 4)
    ret = _dt(2027, 1, 6, 18)
    assert should_remind_on(depart, ret, _dt(2027, 1, 1)) is False
    assert should_remind_on(depart, ret, _dt(2027, 1, 2)) is True
    assert should_remind_on(depart, ret, _dt(2027, 1, 5)) is True
    assert should_remind_on(depart, ret, _dt(2027, 1, 6)) is True
    assert should_remind_on(depart, ret, _dt(2027, 1, 7)) is False


def test_weather_day_reads_like_a_forecast():
    from goalos.services.occasion import describe_weather_day

    text = describe_weather_day(
        day="2026-12-26",
        today=date(2026, 12, 26),
        code=61,
        hi=8,
        lo=2,
        feel_hi=6,
        feel_lo=0,
        rain=80,
    )
    assert "12月26日 周六（今天） 小雨" in text
    assert "日夜温差 6°" in text
    assert "体感 0°～6°" in text
    assert text.count("\n") == 1
    assert "衣着：" in text
    assert "伞" in text
    assert "室外：" in text
    assert "规则" not in text


def test_spot_text_hides_internal_rules():
    from goalos.services.occasion import format_spot, reminder_needs_refresh

    text = format_spot(
        1,
        "老虎滩海洋公园",
        {
            "channels": "参考规则：微信公众号「老虎滩海洋公园」",
            "release": "每天下午17:00放出次日票",
            "concessions": "学生、60到69周岁老人、退役军人凭证件优惠",
            "closed": "每周一闭馆",
        },
        today=date(2026, 12, 26),
    )
    assert "规则" not in text
    assert "在哪买：" in text
    assert "放票时间：每天下午17:00放出次日票" in text
    assert "优惠：" in text
    assert "12月28日周一不开放" in text
    vague = format_spot(
        2,
        "旅顺博物馆",
        {
            "channels": "门票免费，微信公众号「旅顺博物馆」",
            "release": "提前7天，没有具体钟点",
            "concessions": "现役军人免预约",
            "closed": "每周一（法定节假日除外）",
        },
        today=date(2026, 12, 26),
    )
    assert "放票时间" not in vague
    assert "优惠" not in vague
    assert "12月28日周一不开放" in vague
    old = "1. 老虎滩海洋公园：参考规则：官方小程序通常可提前1-7天购票"
    assert reminder_needs_refresh(old) is True
    assert reminder_needs_refresh("12月26日 体感 1°，日夜温差 6°\n衣着：外套。室外：适合。\n没有需要预约或抢票的景点") is False
