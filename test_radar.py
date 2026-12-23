import io, json, os, tempfile, unittest, xml.etree.ElementTree as ET
from datetime import date, timedelta
import fetch_new_rias as F
import rank_and_draft as R

SEC = """<Firm><Info FirmCrdNb="9" BusNm="NEW CO" LegalNm="NEW CO LLC"/><MainAddr City="AUSTIN" State="TX" PhNb="1"/>
<Rgstn FirmType="Registered" St="APPROVED" Dt="2026-12-10"/><FormInfo><Part1A>
<Item1><WebAddrs><WebAddr>https://newco.com</WebAddr><WebAddr>https://linkedin.com/in/x</WebAddr></WebAddrs></Item1>
<Item5A TtlEmp="2"/><Item5B Q5B1="1"/><Item5F Q5F2C="0"/><Item5G Q5G1="Y" Q5G2="N"/></Part1A></FormInfo></Firm>"""
STATE = """<Firm><Info FirmCrdNb="8" BusNm="ST CO"/><MainAddr PhNb="2"/><StateRgstn><Rgltrs>
<Rgltr Cd="VA" St="APPROVED" Dt="2026-12-01"/><Rgltr Cd="MD" St="APPROVED" Dt="2026-12-05"/></Rgltrs></StateRgstn>
<FormInfo><Part1A><Item1><WebAddrs/></Item1><Item3C StateCD="VA"/><Item5A TtlEmp="9"/><Item5G Q5G1="N" Q5G2="Y"/></Part1A></FormInfo></Firm>"""
CFG = R.load_config(os.path.join(os.path.dirname(__file__), "config.json"))


class Fetch(unittest.TestCase):
    since = date(2026, 11, 22)

    def test_sec_firm(self):
        r = F.parse_firm(ET.fromstring(SEC), "sec", self.since)
        self.assertEqual((r["crd"], r["regulator"], r["employees"], r["plans"]), ("9", "SEC", 2, True))
        self.assertEqual((r["website"], r["linkedin_url"]), ("https://newco.com", "https://linkedin.com/in/x"))

    def test_old_sec_firm_dropped(self):
        self.assertIsNone(F.parse_firm(ET.fromstring(SEC.replace("2026-12-10", "2020-01-01")), "sec", self.since))

    def test_state_uses_earliest_approval(self):
        r = F.parse_firm(ET.fromstring(STATE), "state", self.since)
        self.assertEqual(r["reg_date"], "2026-12-01")

    def test_filter_and_sec_precedence(self):
        a = F.parse_firm(ET.fromstring(SEC), "sec", self.since)
        b = F.parse_firm(ET.fromstring(STATE), "state", self.since)
        self.assertEqual(len(F.apply_filter([a, b], 5)), 1)           # state firm has 9 staff
        dup = dict(b, crd="9")
        self.assertEqual([x["regulator"] for x in F.merge_sec_over_state([a], [dup])], ["SEC"])

    def test_breakaway(self):
        p = {"name": "A B", "designations": "", "start": date(2026, 12, 1),
             "prevs": [("MERRILL LYNCH, PIERCE", date(2026, 9, 1))]}
        self.assertTrue(F.summarize_people([p], "2026-12-10")["breakaway"])
        p["prevs"] = [("MERRILL LYNCH, PIERCE", date(2020, 9, 1))]
        self.assertFalse(F.summarize_people([p], "2026-12-10")["breakaway"])


class Score(unittest.TestCase):
    base = {"reg_date": date.today().isoformat(), "employees": "2", "aum": "0", "breakaway": "False",
            "website": "x.com", "founder_name": "A B", "maybe_not_new": "False", "custodian": ""}

    def test_breakaway_ranks_higher_and_scores_in_range(self):
        rows = score_rows([dict(self.base, crd="1", name="a", breakaway="True", prior_firm="UBS"),
                           dict(self.base, crd="2", name="b")])
        self.assertEqual(rows[0]["crd"], "1")
        self.assertTrue(all(0 <= r["score"] <= 100 for r in rows))
        self.assertIn("founder left", rows[0]["why_they_fit"])

    def test_maybe_not_new_penalised(self):
        rows = score_rows([dict(self.base, crd="1", name="a", maybe_not_new="True"), dict(self.base, crd="2", name="b")])
        self.assertEqual(rows[0]["crd"], "2")

    def test_newer_firm_ranks_higher_within_30_days(self):
        today = date.today()
        rows = score_rows([dict(self.base, crd="1", name="a", reg_date=(today - timedelta(days=25)).isoformat()),
                           dict(self.base, crd="2", name="b", reg_date=(today - timedelta(days=3)).isoformat())])
        self.assertEqual(rows[0]["crd"], "2")
        self.assertGreater(rows[0]["score"], rows[1]["score"])

    def test_age_points_never_rise_with_age(self):
        today = date.today()
        pts = [R.age_points((today - timedelta(days=d)).isoformat(), 25, today) for d in range(0, 1200, 5)]
        self.assertEqual(pts, sorted(pts, reverse=True))
        self.assertEqual(pts[0], 25)
        self.assertEqual(pts[-1], 0)

    def test_maybe_not_new_never_beats_its_own_age(self):
        old = (date.today() - timedelta(days=60)).isoformat()
        parts, _ = R.score_row(dict(self.base, reg_date=old, maybe_not_new="True"), CFG, date.today())
        self.assertEqual(parts["firm_age"], R.age_points(old, CFG["weights"]["firm_age"], date.today()))

    def test_aum_dropped_when_most_firms_have_none(self):
        rows = score_rows([dict(self.base, crd="1", name="a"), dict(self.base, crd="2", name="b"),
                           dict(self.base, crd="3", name="c", aum="100000000")])
        for r in rows:
            self.assertNotIn("aum_band", json.loads(r["score_parts"]))
            self.assertTrue(0 <= r["score"] <= 100)

    def test_aum_kept_when_most_firms_report_it(self):
        rows = score_rows([dict(self.base, crd="1", name="a", aum="5000000000"),
                           dict(self.base, crd="2", name="b", aum="100000000"),
                           dict(self.base, crd="3", name="c")])
        self.assertEqual(rows[0]["crd"], "2")   # inside the target band
        self.assertIn("aum_band", json.loads(rows[0]["score_parts"]))

    def test_reason_never_claims_band_for_unknown_aum(self):
        rows = score_rows([dict(self.base, crd="1", name="a", aum="100000000"),
                           dict(self.base, crd="2", name="b", aum="100000000"),
                           dict(self.base, crd="3", name="c", website="", founder_name="", employees="9")])
        unknown = next(r for r in rows if r["crd"] == "3")
        self.assertIn("aum_band", json.loads(unknown["score_parts"]))
        self.assertNotIn("AUM", unknown["why_they_fit"])

    def test_template_draft_is_short_and_truthful(self):
        s, b = R.draft_template(dict(self.base, name="X CAPITAL LLC", breakaway="True", prior_firm="UBS"), CFG)
        self.assertLess(len(b.split()), 90)
        self.assertIn("X Capital LLC", b)


def score_rows(rows):
    for r in rows:
        r.setdefault("prior_firm", ""), r.setdefault("prior_firm_end", "")
    return R.score(rows, CFG)


if __name__ == "__main__":
    unittest.main()
