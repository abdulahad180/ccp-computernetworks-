"""The dashboard must run without an exception for every protocol."""
import logging
import unittest
from pathlib import Path

try:
    logging.disable(logging.WARNING)
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@unittest.skipIf(AppTest is None, "streamlit is not installed")
class DashboardTests(unittest.TestCase):
    def test_every_protocol(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        for name in at.sidebar.selectbox[0].options:
            with self.subTest(protocol=name):
                at.sidebar.selectbox[0].select(name).run()
                self.assertFalse(at.exception)

    def test_bad_settings_show_an_error(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        at.sidebar.number_input[4].set_value(100).run()       # buffer smaller than one MSS
        self.assertFalse(at.exception)
        self.assertEqual(len(at.error), 1)


if __name__ == "__main__":
    unittest.main()
