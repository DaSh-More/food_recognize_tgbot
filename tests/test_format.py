from bot.formatting import format_meal, progress_bar


def test_progress_bar_empty():
    assert progress_bar(0, 100, width=10) == "▱" * 10


def test_progress_bar_half():
    assert progress_bar(50, 100, width=10) == "▰" * 5 + "▱" * 5


def test_progress_bar_clamps_over_target():
    assert progress_bar(200, 100, width=10) == "▰" * 10


def test_progress_bar_zero_target_is_safe():
    assert progress_bar(50, 0, width=10) == "▱" * 10


def test_format_meal_contains_ru_name_and_share_and_confidence():
    dets = [
        {"class": "rice", "area_ratio": 0.62, "confidence": 0.88},
        {"class": "chicken_duck", "area_ratio": 0.38, "confidence": 0.74},
    ]
    nutrients = {"protein": 12.4, "fat": 6.1, "carbs": 41.8, "calories": 271.0}
    text = format_meal(dets, nutrients, 250)
    assert "Рис" in text
    assert "62%" in text
    assert "88%" in text
    assert "Курица/утка" in text
    assert "250" in text
    assert "271" in text  # calories rounded
    assert "отправьте число" in text.lower()


def test_format_meal_unknown_class_falls_back_to_raw():
    dets = [{"class": "mystery", "area_ratio": 1.0, "confidence": 0.5}]
    nutrients = {"protein": 0.0, "fat": 0.0, "carbs": 0.0, "calories": 0.0}
    text = format_meal(dets, nutrients, 250)
    assert "mystery" in text
