import unittest

from units.temperature import celsius_to_fahrenheit, fahrenheit_to_celsius


class CelsiusToFahrenheit(unittest.TestCase):
    def test_freezing_and_boiling(self):
        self.assertEqual(celsius_to_fahrenheit(0), 32)
        self.assertEqual(celsius_to_fahrenheit(100), 212)

    def test_minus_forty_is_the_same_in_both(self):
        self.assertEqual(celsius_to_fahrenheit(-40), -40)


class FahrenheitToCelsius(unittest.TestCase):
    def test_freezing_and_boiling(self):
        self.assertEqual(fahrenheit_to_celsius(32), 0)
        self.assertEqual(fahrenheit_to_celsius(212), 100)

    def test_minus_forty_is_the_same_in_both(self):
        self.assertEqual(fahrenheit_to_celsius(-40), -40)

    def test_round_trip(self):
        for c in (-273.15, -12.5, 0, 37, 1000):
            self.assertAlmostEqual(fahrenheit_to_celsius(celsius_to_fahrenheit(c)), c)


if __name__ == "__main__":
    unittest.main()
