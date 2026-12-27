import unittest

import dashboard


class DashboardTests(unittest.TestCase):
    def test_merge_usage_higher_wins_same_dict(self):
        dst = {"2026-12-27": {"replies": 5}}
        out = dashboard.merge_usage(dst, {"2026-12-27": {"replies": 3, "charts": 9},
                                          "bad": "x", "2026-12-28": {"replies": -1}})
        self.assertIs(out, dst)
        self.assertEqual(dst["2026-12-27"], {"replies": 5, "charts": 9})

    def test_defaults_cover_nav_and_pause(self):
        for key in ("paused", "nav_style", "nav_anim", "learning", "mode"):
            self.assertIn(key, dashboard.DEFAULTS)

    def test_page_matches_source_file(self):
        with open("dashboard-page.html", encoding="utf-8") as fh:
            self.assertEqual(dashboard.PAGE, fh.read())


if __name__ == "__main__":
    unittest.main()
