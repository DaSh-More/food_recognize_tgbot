"""Таблица нутриентов (на 100 г, источник — USDA) и расчёт БЖУ."""

# Порядок = индексы модели 0..24 (yolo11s-seg, FoodSeg). НЕ менять.
CLASS_NAMES = [
    "ice_cream", "cheese_butter", "cake", "egg", "steak", "pork",
    "chicken_duck", "sausage", "sauce", "fish", "shrimp", "soup",
    "bread", "corn", "pizza", "pasta", "rice", "pie", "potato",
    "cauliflower", "tomato", "lettuce", "cucumber", "carrot", "broccoli",
]

RU_NAMES = {
    "ice_cream": "Мороженое",
    "cheese_butter": "Сыр/масло",
    "cake": "Торт",
    "egg": "Яйцо",
    "steak": "Стейк",
    "pork": "Свинина",
    "chicken_duck": "Курица/утка",
    "sausage": "Колбаса/сосиски",
    "sauce": "Соус",
    "fish": "Рыба",
    "shrimp": "Креветки",
    "soup": "Суп",
    "bread": "Хлеб",
    "corn": "Кукуруза",
    "pizza": "Пицца",
    "pasta": "Паста",
    "rice": "Рис",
    "pie": "Пирог",
    "potato": "Картофель",
    "cauliflower": "Цветная капуста",
    "tomato": "Помидор",
    "lettuce": "Салат",
    "cucumber": "Огурец",
    "carrot": "Морковь",
    "broccoli": "Брокколи",
}

# На 100 г: ориентировочные значения USDA FoodData Central (сырые/типичные формы).
NUTRIENT_TABLE = {
    "ice_cream": {"protein": 3.5, "fat": 11.0, "carbs": 24.0},
    "cheese_butter": {"protein": 21.0, "fat": 33.0, "carbs": 1.3},
    "cake": {"protein": 5.0, "fat": 15.0, "carbs": 50.0},
    "egg": {"protein": 12.6, "fat": 9.5, "carbs": 0.7},
    "steak": {"protein": 21.0, "fat": 11.0, "carbs": 0.0},
    "pork": {"protein": 17.0, "fat": 21.0, "carbs": 0.0},
    "chicken_duck": {"protein": 20.0, "fat": 11.0, "carbs": 0.0},
    "sausage": {"protein": 13.0, "fat": 29.0, "carbs": 2.5},
    "sauce": {"protein": 1.0, "fat": 5.0, "carbs": 10.0},
    "fish": {"protein": 20.0, "fat": 8.0, "carbs": 0.0},
    "shrimp": {"protein": 20.0, "fat": 1.0, "carbs": 0.2},
    "soup": {"protein": 2.5, "fat": 1.5, "carbs": 6.0},
    "bread": {"protein": 9.0, "fat": 3.2, "carbs": 49.0},
    "corn": {"protein": 3.3, "fat": 1.4, "carbs": 19.0},
    "pizza": {"protein": 11.0, "fat": 10.0, "carbs": 33.0},
    "pasta": {"protein": 5.8, "fat": 0.9, "carbs": 25.0},
    "rice": {"protein": 2.7, "fat": 0.3, "carbs": 28.2},
    "pie": {"protein": 3.0, "fat": 14.0, "carbs": 34.0},
    "potato": {"protein": 2.0, "fat": 0.1, "carbs": 17.0},
    "cauliflower": {"protein": 1.9, "fat": 0.3, "carbs": 5.0},
    "tomato": {"protein": 0.9, "fat": 0.2, "carbs": 3.9},
    "lettuce": {"protein": 1.4, "fat": 0.2, "carbs": 2.9},
    "cucumber": {"protein": 0.7, "fat": 0.1, "carbs": 3.6},
    "carrot": {"protein": 0.9, "fat": 0.2, "carbs": 9.6},
    "broccoli": {"protein": 2.8, "fat": 0.4, "carbs": 6.6},
}

# Инвариант: множества ключей обязаны совпадать.
assert set(CLASS_NAMES) == set(NUTRIENT_TABLE) == set(RU_NAMES), (
    "Несовпадение ключей CLASS_NAMES / NUTRIENT_TABLE / RU_NAMES"
)


def calculate_nutrients(detections: list[dict], portion_mass_g: float) -> dict:
    """Считает БЖУ и калории по списку детекций и массе порции."""
    total_area = sum(d.get("area_ratio", 0.0) for d in detections)
    if total_area == 0:
        return {"protein": 0.0, "fat": 0.0, "carbs": 0.0, "calories": 0.0}

    protein = fat = carbs = 0.0
    for d in detections:
        cls = d.get("class")
        info = NUTRIENT_TABLE.get(cls)
        if info is None:
            continue  # неизвестный класс — не учитываем, но не падаем
        weight = d.get("area_ratio", 0.0) / total_area
        component_mass = portion_mass_g * weight
        protein += info["protein"] * component_mass / 100
        fat += info["fat"] * component_mass / 100
        carbs += info["carbs"] * component_mass / 100

    calories = 4 * protein + 9 * fat + 4 * carbs
    return {"protein": protein, "fat": fat, "carbs": carbs, "calories": calories}
