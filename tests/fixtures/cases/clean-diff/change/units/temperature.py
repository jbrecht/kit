"""Temperature conversions. Every function takes and returns a float."""


def celsius_to_fahrenheit(c: float) -> float:
    """Degrees Celsius to degrees Fahrenheit."""
    return c * 9 / 5 + 32


def fahrenheit_to_celsius(f: float) -> float:
    """Degrees Fahrenheit to degrees Celsius."""
    return (f - 32) * 5 / 9
