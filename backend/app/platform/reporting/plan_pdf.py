"""Build a client-shareable PDF from a stored seven_day_plan."""
from io import BytesIO
from typing import Any, Dict, List, Optional

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


MEAL_ORDER = [
    "breakfast",
    "snack1",
    "lunch",
    "snack2",
    "dinner",
    "snack3",
]


def _meal_sort_key(meal_name: str) -> int:
    try:
        return MEAL_ORDER.index(meal_name.lower())
    except ValueError:
        return len(MEAL_ORDER)


def build_plan_pdf(
    *,
    client_name: str,
    plan_version: Optional[int],
    created_at: str,
    seven_day_plan: Dict[str, Any],
    allow_partial: bool = False,
) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Diet Plan v{plan_version or 1}",
    )
    styles = getSampleStyleSheet()
    story: List[Any] = [
        Paragraph("Diet Plan", styles["Title"]),
        Paragraph(f"Client: {client_name}", styles["Heading2"]),
        Paragraph(f"Version: {plan_version or 1}", styles["Normal"]),
        Paragraph(f"Created: {created_at}", styles["Normal"]),
        Spacer(1, 8),
    ]

    average = ((seven_day_plan.get("nutrition_summary") or {}).get("average_daily") or {})
    if average:
        story.append(
            Paragraph(
                "Average daily nutrition: "
                f"{average.get('calories', '—')} kcal, "
                f"protein {average.get('protein_g', '—')} g, "
                f"carbs {average.get('carbs_g', '—')} g, "
                f"fat {average.get('fat_g', '—')} g",
                styles["Normal"],
            )
        )
        story.append(Spacer(1, 10))

    days = seven_day_plan.get("days") or {}
    for day_key in sorted(days.keys(), key=lambda key: int(str(key).split("_")[-1]) if str(key).split("_")[-1].isdigit() else 0):
        day = days[day_key] or {}
        day_label = f"Day {day.get('day_number') or day_key}"
        if day.get("day_name"):
            day_label += f" · {day['day_name']}"
        story.append(Paragraph(day_label, styles["Heading2"]))

        meals = day.get("meals") or {}
        for meal_name in sorted(meals.keys(), key=_meal_sort_key):
            meal = meals[meal_name] or {}
            recipe = meal.get("recipe") or {}
            foods = meal.get("allocated_foods") or []
            dish = recipe.get("dish_name") or ", ".join(
                food.get("display_name") or food.get("food_id") or "" for food in foods
            ) or meal_name
            story.append(Paragraph(f"{meal_name.replace('_', ' ').title()}: {dish}", styles["Heading3"]))

            if not recipe:
                story.append(Paragraph("Recipe unavailable.", styles["Italic"]))
                if not allow_partial:
                    continue

            ingredients = recipe.get("ingredients") or [
                f"{food.get('display_name')} — {food.get('quantity_g')} g" for food in foods
            ]
            if ingredients:
                story.append(Paragraph("Ingredients", styles["Heading4"]))
                for item in ingredients:
                    story.append(Paragraph(f"• {item}", styles["Normal"]))

            steps = recipe.get("cooking_steps") or []
            if steps:
                story.append(Paragraph("Method", styles["Heading4"]))
                for index, step in enumerate(steps, start=1):
                    story.append(Paragraph(f"{index}. {step}", styles["Normal"]))

            if recipe.get("approx_cooking_time_minutes"):
                story.append(Paragraph(f"Cook time: {recipe['approx_cooking_time_minutes']} minutes", styles["Normal"]))
            if recipe.get("serving_instructions"):
                story.append(Paragraph(str(recipe["serving_instructions"]), styles["Normal"]))

            nutrition = meal.get("total_nutrition") or {}
            if nutrition.get("calories") is not None:
                story.append(
                    Paragraph(
                        f"Meal nutrition: {nutrition.get('calories')} kcal, "
                        f"protein {nutrition.get('protein_g', '—')} g",
                        styles["Normal"],
                    )
                )
            story.append(Spacer(1, 6))

    doc.build(story)
    return buffer.getvalue()
