"""Platform plan PDF export tests."""
import uuid

from app.platform.data.repositories.platform_assessment_repository import PlatformAssessmentRepository
from app.platform.data.repositories.platform_diet_plan_repository import PlatformDietPlanRepository


def _seven_day_plan(failed=False):
    recipe = None if failed else {
        "dish_name": "Vegetable Poha",
        "ingredients": ["Poha – 60 g"],
        "cooking_steps": ["Rinse poha", "Cook with vegetables"],
        "approx_cooking_time_minutes": 15,
        "serving_instructions": "Serve hot",
    }
    return {
        "plan_duration_days": 1,
        "days": {
            "day_1": {
                "day_number": 1,
                "day_name": "Monday",
                "meals": {
                    "breakfast": {
                        "meal_name": "breakfast",
                        "recipe": recipe,
                        "allocated_foods": [{
                            "food_id": "poha",
                            "display_name": "Poha",
                            "quantity_g": 60,
                            "nutrition": {"calories": 200, "protein_g": 4, "carbs_g": 40, "fat_g": 1},
                        }],
                        "total_nutrition": {"calories": 200, "protein_g": 4},
                        "validation": {"is_valid": not failed, "warnings": [], "validation_failed": failed},
                    }
                },
            }
        },
        "nutrition_summary": {"average_daily": {"calories": 200, "protein_g": 4, "carbs_g": 40, "fat_g": 1}},
    }


def _create_plan(platform_db, client, meal_plan):
    assessment = PlatformAssessmentRepository(platform_db).create({
        "client_id": client.id,
        "assessment_snapshot": {"client_context": {"age": 30}},
        "assessment_status": "draft",
    })
    return PlatformDietPlanRepository(platform_db).create({
        "client_id": client.id,
        "assessment_id": assessment.id,
        "plan_version": 1,
        "status": "active",
        "meal_plan": meal_plan,
        "explanations": {},
        "constraints_snapshot": {},
    })


def test_export_pdf_success(platform_client, create_test_client, platform_db):
    client = create_test_client(name="Export Client")
    plan = _create_plan(platform_db, client, {"seven_day_plan": _seven_day_plan()})
    response = platform_client.get(f"/api/v1/platform/plans/{plan.id}/export?format=pdf")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.content.startswith(b"%PDF")
    assert len(response.content) > 100


def test_export_missing_plan_returns_404(platform_client):
    response = platform_client.get(f"/api/v1/platform/plans/{uuid.uuid4()}/export?format=pdf")
    assert response.status_code == 404


def test_export_without_seven_day_plan_returns_422(platform_client, create_test_client, platform_db):
    client = create_test_client(name="Incomplete Client")
    plan = _create_plan(platform_db, client, {"category_wise_foods": {"cereal": []}})
    response = platform_client.get(f"/api/v1/platform/plans/{plan.id}/export?format=pdf")
    assert response.status_code == 422


def test_export_failed_recipe_returns_409_unless_partial(platform_client, create_test_client, platform_db):
    client = create_test_client(name="Partial Client")
    plan = _create_plan(platform_db, client, {"seven_day_plan": _seven_day_plan(failed=True)})
    blocked = platform_client.get(f"/api/v1/platform/plans/{plan.id}/export?format=pdf")
    assert blocked.status_code == 409
    allowed = platform_client.get(f"/api/v1/platform/plans/{plan.id}/export?format=pdf&allow_partial=true")
    assert allowed.status_code == 200
    assert allowed.content.startswith(b"%PDF")
