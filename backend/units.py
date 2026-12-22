"""International length conversions. Store distances and elevations in meters."""

M_PER_MILE = 1609.344
M_PER_KM = 1000
M_PER_FOOT = 0.3048


def miles_to_m(value: float) -> float:
    return value * M_PER_MILE


def m_to_miles(value: float) -> float:
    return value / M_PER_MILE


def km_to_m(value: float) -> float:
    return value * M_PER_KM


def m_to_km(value: float) -> float:
    return value / M_PER_KM


def feet_to_m(value: float) -> float:
    return value * M_PER_FOOT


def m_to_feet(value: float) -> float:
    return value / M_PER_FOOT
