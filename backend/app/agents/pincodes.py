"""City from pincode, for the metros where the 3-digit sorting district is unambiguous.

Used only when a customer changes the pincode without restating the city, so the TMS is not
sent "Mumbai - 560038". Unknown prefixes return None and the shipment's city is kept.
"""
METRO_PREFIX = {
    "110": "Delhi", "400": "Mumbai", "411": "Pune", "560": "Bengaluru", "600": "Chennai", "500": "Hyderabad",
    "700": "Kolkata", "380": "Ahmedabad", "302": "Jaipur", "226": "Lucknow", "800": "Patna",
    "641": "Coimbatore", "625": "Madurai", "160": "Chandigarh", "452": "Indore", "440": "Nagpur",
}


def city_for_pincode(pincode: str | None) -> str | None:
    if not pincode or len(pincode) != 6 or not pincode.isdigit():
        return None
    return METRO_PREFIX.get(pincode[:3])


def resolve_city(pincode: str, stated_city: str | None, shipment_city: str, shipment_pincode: str | None) -> str:
    """Stated city wins; else the metro implied by a changed pincode; else the shipment's city."""
    if stated_city:
        return stated_city
    implied = city_for_pincode(pincode)
    if implied and (shipment_pincode or "")[:3] != pincode[:3] and implied.lower() != (shipment_city or "").lower():
        return implied
    return shipment_city
