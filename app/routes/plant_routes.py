"""
Роуты для растений
"""

from fastapi import APIRouter, Depends, HTTPException
from app.auth import get_current_user, UserSession
from app.plant_service import get_plant_service

router = APIRouter(prefix="/api/plants")


@router.get("/")
async def list_plants(user: UserSession = Depends(get_current_user)):
    """Список всех растений"""
    plant_service = get_plant_service()
    plants = plant_service.get_all_plants()

    return {
        "plants": [
            {
                "id": p.identifier,
                "image": p.image_path,
                "name": p.name
            }
            for p in plants
        ]
    }


@router.get("/{plant_id}")
async def get_plant(
        plant_id: str,
        user: UserSession = Depends(get_current_user)
):
    """Информация о растении"""
    plant_service = get_plant_service()
    plant = plant_service.get_plant_info(plant_id)

    if not plant:
        raise HTTPException(status_code=404, detail="Растение не найдено")

    return {
        "id": plant.identifier,
        "image": plant.image_path,
        "name": plant.name
    }
