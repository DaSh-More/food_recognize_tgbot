"""Таблица нутриентов (на 100 г, источник — USDA) и расчёт БЖУ."""

# Порядок = индексы модели 0..24. НЕ менять.
CLASS_NAMES = [
    "rice", "bread", "egg", "chicken_duck", "pork", "steak", "fish",
    "shrimp", "tomato", "potato", "carrot", "broccoli", "lettuce",
    "cucumber", "corn", "pepper", "onion", "cheese_butter", "pasta",
    "pizza", "cake", "pie", "ice_cream", "sauce", "soup",
]

RU_NAMES = {
    "rice": "Рис",
    "bread": "Хлеб",
    "egg": "Яйцо",
    "chicken_duck": "Курица/утка",
    "pork": "Свинина",
    "steak": "Стейк",
    "fish": "Рыба",
    "shrimp": "Креветки",
    "tomato": "Помидор",
    "potato": "Картофель",
    "carrot": "Морковь",
    "broccoli": "Брокколи",
    "lettuce": "Салат",
    "cucumber": "Огурец",
    "corn": "Кукуруза",
    "pepper": "Перец",
    "onion": "Лук",
    "cheese_butter": "Сыр/масло",
    "pasta": "Паста",
    "pizza": "Пицца",
    "cake": "Торт",
    "pie": "Пирог",
    "ice_cream": "Мороженое",
    "sauce": "Соус",
    "soup": "Суп",
}

# На 100 г: ориентировочные значения USDA FoodData Central (сырые/типичные формы).
NUTRIENT_TABLE = {
    "rice": {"protein": 2.7, "fat": 0.3, "carbs": 28.2},
    "bread": {"protein": 9.0, "fat": 3.2, "carbs": 49.0},
    "egg": {"protein": 12.6, "fat": 9.5, "carbs": 0.7},
    "chicken_duck": {"protein": 20.0, "fat": 11.0, "carbs": 0.0},
    "pork": {"protein": 17.0, "fat": 21.0, "carbs": 0.0},
    "steak": {"protein": 21.0, "fat": 11.0, "carbs": 0.0},
    "fish": {"protein": 20.0, "fat": 8.0, "carbs": 0.0},
    "shrimp": {"protein": 20.0, "fat": 1.0, "carbs": 0.2},
    "tomato": {"protein": 0.9, "fat": 0.2, "carbs": 3.9},
    "potato": {"protein": 2.0, "fat": 0.1, "carbs": 17.0},
    "carrot": {"protein": 0.9, "fat": 0.2, "carbs": 9.6},
    "broccoli": {"protein": 2.8, "fat": 0.4, "carbs": 6.6},
    "lettuce": {"protein": 1.4, "fat": 0.2, "carbs": 2.9},
    "cucumber": {"protein": 0.7, "fat": 0.1, "carbs": 3.6},
    "corn": {"protein": 3.3, "fat": 1.4, "carbs": 19.0},
    "pepper": {"protein": 1.0, "fat": 0.3, "carbs": 6.0},
    "onion": {"protein": 1.1, "fat": 0.1, "carbs": 9.3},
    "cheese_butter": {"protein": 21.0, "fat": 33.0, "carbs": 1.3},
    "pasta": {"protein": 5.8, "fat": 0.9, "carbs": 25.0},
    "pizza": {"protein": 11.0, "fat": 10.0, "carbs": 33.0},
    "cake": {"protein": 5.0, "fat": 15.0, "carbs": 50.0},
    "pie": {"protein": 3.0, "fat": 14.0, "carbs": 34.0},
    "ice_cream": {"protein": 3.5, "fat": 11.0, "carbs": 24.0},
    "sauce": {"protein": 1.0, "fat": 5.0, "carbs": 10.0},
    "soup": {"protein": 2.5, "fat": 1.5, "carbs": 6.0},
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
