import unittest

from units.temperature import celsius_to_fahrenheit


class CelsiusToFahrenheit(unittest.TestCase):
    def test_freezing_and_boiling(self):
        self.assertEqual(celsius_to_fahrenheit(0), 32)
        self.assertEqual(celsius_to_fahrenheit(100), 212)

    def test_minus_forty_is_the_same_in_both(self):
        self.assertEqual(celsius_to_fahrenheit(-40), -40)


if __name__ == "__main__":
    unittest.main()
