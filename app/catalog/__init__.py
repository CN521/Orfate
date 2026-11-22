from decimal import Decimal

ELEMENT_NAMES = {
    "wood": "木",
    "fire": "火",
    "earth": "土",
    "metal": "金",
    "water": "水",
}


def display_attributes(composition, *, minimum=10, attributeless=False):
    if attributeless or not composition:
        return []
    shares = {key: Decimal(str(composition.get(key, 0))) for key in ELEMENT_NAMES}
    return [
        ELEMENT_NAMES[key]
        for key in sorted(shares, key=shares.__getitem__, reverse=True)
        if shares[key] > 0 and shares[key] >= Decimal(str(minimum))
    ]
