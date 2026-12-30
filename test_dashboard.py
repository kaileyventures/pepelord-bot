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

    def test_host_row_tiny_and_mobile_optimized(self):
        # one small row: label, tiny host pill, tiny switch button
        self.assertIn(".hostpanel{padding:10px 14px;display:flex;", dashboard.PAGE)
        self.assertIn(".hostwrap span{padding:4px 12px;font-size:12.5px;", dashboard.PAGE)
        self.assertIn(".switchbtn{position:relative;overflow:hidden;width:auto;",
                      dashboard.PAGE)
        self.assertNotIn("min(360px", dashboard.PAGE)
        # mobile: label hides, pill stretches, switch stays a tap target
        self.assertIn("@media(max-width:520px){.hostpanel{padding:10px 12px;",
                      dashboard.PAGE)
        self.assertIn(".hostlabel{display:none}", dashboard.PAGE)
        self.assertIn(".segwrap::before{content:\"\";position:absolute;left:4px;",
                      dashboard.PAGE)

    def test_page_matches_source_file(self):
        with open("dashboard-page.html", encoding="utf-8") as fh:
            self.assertEqual(dashboard.PAGE, fh.read())


if __name__ == "__main__":
    unittest.main()
