import pytest

from bot import nutrients
from bot.nutrients import CLASS_NAMES, NUTRIENT_TABLE, RU_NAMES, calculate_nutrients


def test_class_names_has_exactly_25_in_order():
    assert len(CLASS_NAMES) == 25
    assert CLASS_NAMES[0] == "ice_cream"
    assert CLASS_NAMES[-1] == "broccoli"


def test_key_sets_match_across_tables():
    assert set(CLASS_NAMES) == set(NUTRIENT_TABLE)
    assert set(CLASS_NAMES) == set(RU_NAMES)


def test_empty_detections_returns_zeros():
    result = calculate_nutrients([], 250)
    assert result == {"protein": 0.0, "fat": 0.0, "carbs": 0.0, "calories": 0.0}


def test_total_area_zero_returns_zeros():
    dets = [{"class": "rice", "area_ratio": 0.0}]
    assert calculate_nutrients(dets, 250)["calories"] == 0.0


def test_single_detection_uses_full_mass():
    # rice: P2.7 F0.3 C28.2 per 100g, full 100g portion
    dets = [{"class": "rice", "area_ratio": 0.5}]
    r = calculate_nutrients(dets, 100)
    assert r["protein"] == pytest.approx(2.7)
    assert r["fat"] == pytest.approx(0.3)
    assert r["carbs"] == pytest.approx(28.2)
    # Atwater 4/9/4
    assert r["calories"] == pytest.approx(4 * 2.7 + 9 * 0.3 + 4 * 28.2)


def test_area_ratio_is_normalized():
    # two equal areas that do NOT sum to 1 -> each gets half the mass
    dets = [
        {"class": "rice", "area_ratio": 0.3},
        {"class": "rice", "area_ratio": 0.3},
    ]
    r = calculate_nutrients(dets, 100)
    # same as one rice detection over 100g
    assert r["protein"] == pytest.approx(2.7)


def test_unknown_class_is_skipped_not_crash():
    dets = [
        {"class": "rice", "area_ratio": 0.5},
        {"class": "unicorn_meat", "area_ratio": 0.5},
    ]
    r = calculate_nutrients(dets, 100)
    # rice weight = 0.5 / 1.0 = 0.5 -> 50g rice
    assert r["protein"] == pytest.approx(2.7 * 0.5)


def test_invariant_assert_fires_on_mismatch():
    # Re-execute the module's source with one key removed from a single table so
    # the key sets no longer match. The module's import-time `assert` must fire.
    # NOTE: importlib.reload() rebuilds every table fresh from source, so mutating
    # a live table cannot trigger the assert; we instead exec a tampered source.
    src = open(nutrients.__file__, encoding="utf-8").read()
    tampered = src.replace('    "rice": "Рис",\n', "", 1)
    assert tampered != src, "test fixture failed to tamper the source"
    code = compile(tampered, nutrients.__file__, "exec")
    with pytest.raises(AssertionError):
        exec(code, {"__name__": "nutrients_tampered_for_test"})


def test_detection_missing_area_ratio_does_not_crash():
    # One detection has no area_ratio; another valid one keeps total_area != 0.
    dets = [
        {"class": "rice", "confidence": 0.9},          # missing area_ratio
        {"class": "egg", "area_ratio": 0.5, "confidence": 0.8},
    ]
    r = calculate_nutrients(dets, 250)
    # missing area_ratio is treated as 0 contribution; egg gets full weight (0.5/0.5=1)
    # egg per 100g: P12.6 F9.5 C0.7 over 250g
    assert r["protein"] == pytest.approx(12.6 * 250 / 100)
    assert r["fat"] == pytest.approx(9.5 * 250 / 100)
    assert r["carbs"] == pytest.approx(0.7 * 250 / 100)
