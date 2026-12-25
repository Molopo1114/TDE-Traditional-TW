import unittest

from tft_assistant import is_newer_version


class TaiwanHotfixVersionTests(unittest.TestCase):
    def test_tw_fix_is_newer_than_plain_136(self):
        self.assertTrue(is_newer_version("v1.3.6-tw-fix", "1.3.6"))
        self.assertFalse(is_newer_version("v1.3.6-tw-fix", "1.3.6-tw-fix"))

    def test_real_upstream_patch_release_is_newer_than_tw_fix(self):
        self.assertTrue(is_newer_version("v1.3.7", "1.3.6-tw-fix"))
        self.assertFalse(is_newer_version("v1.3.5", "1.3.6-tw-fix"))


if __name__ == "__main__":
    unittest.main()
