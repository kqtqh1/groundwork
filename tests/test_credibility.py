"""Source metadata, duplicates, evidence strength and conflict details. Run with python -m unittest tests.test_credibility."""
import unittest

from groundwork import credibility as c


def st(source, quote, verified=True):
    return dict(source=source, quote=quote, verified=verified)


class CredibilityTests(unittest.TestCase):
    def test_metadata_reads_dates_and_authors_and_says_unknown_otherwise(self):
        web = c.source_metadata("https://www.example.org/news/orchid", ["# Orchid results\nBy Maria Santos\nPublished 3 March 2026. Revenue rose."])
        self.assertEqual((web["kind"], web["site"], web["title"], web["author"], web["published"]),
                         ("web page", "example.org", "Orchid results", "Maria Santos", "3 March 2026"))
        bare = c.source_metadata("/api/files/abc/Report%201.pdf", ["Page 1\nNumbers only 2026"])
        self.assertEqual((bare["kind"], bare["name"], bare["published"], bare["author"], bare["site"]),
                         ("uploaded file", "Report 1.pdf", "unknown", "unknown", "unknown"))

    def test_republished_copy_is_a_duplicate_and_counts_once(self):
        text = ["Request a refund within 30 days of delivery. Standard shipping is free on all orders. " * 3]
        dup = c.duplicates({"a": text, "b": ["Partner notice: copied from the seller. "] + text, "c": ["Something else entirely here."]})
        self.assertEqual(dup, {"b": "a"})
        finding = dict(status="agreed", statements=[st(1, "x"), st(2, "x")])
        label, reason, independent = c.strength(finding, {2: 1})
        self.assertEqual((label, independent), ("limited", 1))
        self.assertIn("counted once", reason)
        self.assertEqual(c.strength(finding, {})[0], "strong")

    def test_strength_labels(self):
        self.assertEqual(c.strength(dict(status="agreed", statements=[st(1, "x", False)]), {})[0], "unverified")
        self.assertEqual(c.strength(dict(status="conflict", statements=[st(1, "x"), st(2, "y")]), {})[0], "contested")
        self.assertEqual(c.strength(dict(status="single", support="partially supported", statements=[st(1, "x")]), {})[0], "limited")
        for label in ("strong", "limited", "contested", "unverified"):
            self.assertNotIn("%", label)

    def test_conflict_differences_separate_dates_and_numbers(self):
        f = dict(status="conflict", statements=[st(1, "Late enrollment closes on 20 January 2026."),
                                                st(2, "Refunds in 60 days, $8 shipping."), st(3, "nope", False)])
        diff = c.differences(f)
        self.assertEqual([(d["dates"], d["numbers"]) for d in diff], [(["20 January 2026"], []), ([], ["60", "8"])])

    def test_annotate_adds_fields(self):
        result = dict(sources=["https://a.example/x", "https://b.example/y"], findings=[
            dict(point="p", status="conflict", statements=[st(1, "30 days"), st(2, "60 days")])])
        c.annotate(result, {"https://a.example/x": ["Alpha text one two three four five"], "https://b.example/y": ["Beta other words here now"]})
        self.assertEqual([i["duplicate_of"] for i in result["source_info"]], [None, None])
        self.assertEqual(result["findings"][0]["strength"], "contested")
        self.assertIn("differences", result["findings"][0])


    def test_review_regressions(self):
        diff = c.differences(dict(statements=[st(1, "Refund within 5 days, effective 15 March 2025"), st(2, "Fee is 20 pesos since March 2020")]))
        self.assertEqual([d["numbers"] for d in diff], [["5"], ["20"]])
        # one verified side is not a contest
        self.assertNotEqual(c.strength(dict(status="conflict", statements=[st(1, "a"), st(2, "b", False)]), {})[0], "contested")
        # a page and its copy agreeing is not common ground
        text = ["Request a refund within 30 days of delivery. Standard shipping is free on all orders. " * 3]
        result = dict(sources=["https://a.example/p", "https://mirror.example/p"],
                      findings=[dict(point="p", status="agreed", statements=[st(1, "x"), st(2, "x")])])
        c.annotate(result, {"https://a.example/p": text, "https://mirror.example/p": text})
        self.assertEqual((result["findings"][0]["status"], result["source_info"][1]["duplicate_of"]), ("single", 1))
        # an upload's location line is not its title
        self.assertEqual(c.source_metadata("/api/files/k/r.pdf", ["Page 1\nAnnual report\nMore"])["title"], "Annual report")

if __name__ == "__main__":
    unittest.main()
