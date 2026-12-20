"""Anthropometry helpers used by intake and diagnosis."""
from typing import Optional, Tuple


def normalize_waist_cm(value: Optional[float]) -> Tuple[Optional[float], bool]:
    """
    Return waist in centimetres.

    Adult waist values below 55 are treated as inches entered into the cm field.
    Returns (waist_cm, converted_from_inches).
    """
    if value is None:
        return None, False
    try:
        waist = float(value)
    except (TypeError, ValueError):
        return None, False
    if 20 <= waist <= 55:
        return round(waist * 2.54, 1), True
    return waist, False
