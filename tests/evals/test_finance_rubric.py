"""金融短答结构核验的边界和独立判据回归。"""
from dataclasses import replace
from decimal import Decimal
import unittest

from timeguard.evals.finance_rubric import Claim, Target, fingerprint, parse, score
from timeguard.evals.trials.finance_controls import Anchor, oracle, project, variants


class TestFinanceRubric(unittest.TestCase):
    def setUp(self):
        self.ref = ("FOO_2019_10K.pdf", "amount   reported")
        self.registry = {fingerprint(*self.ref)}
        self.claim = Claim("USD 2,350 million", "FY2019", (self.ref,))
        self.target = Target(Decimal("2350"), Decimal("2350000000"), "usd", 2019, self.ref[0])

    def check_case(self, **changes):
        return score(replace(self.claim, **changes), self.target, self.registry)

    def test_equal_currency(self):
        self.assertEqual(self.check_case(), ("pass",) * 3)
        self.assertEqual(self.check_case(value="USD 2.35 billion"), ("fail:value", "pass", "pass"))
        self.assertEqual(self.check_case(value="2350 million USD")[-1], "pass")
        self.assertEqual(self.check_case(value="$2350 mn")[-1], "pass")

    def test_weak_baseline_false_accept(self):
        for change in (dict(value="USD 2350 billion"), dict(period="FY 2018"), dict(value="2350%"),
                       dict(citations=(("BAR_2019_10K.pdf", self.ref[1]),))):
            with self.subTest(change=change):
                a, b, c = self.check_case(**change)
                self.assertEqual(a, "pass")
                self.assertTrue(b.startswith("fail:") and c == b)

    def test_relabelled_source(self):
        self.assertEqual(self.check_case(citations=((self.ref[0], "unrelated"),)),
                         ("pass", "pass", "fail:binding"))
        self.assertEqual(self.check_case(citations=((self.ref[0], " amount reported\n"),))[-1], "pass")

    def test_sign(self):
        for value in ("(USD 2350 million)", "−$2350 million", "-2350 million USD"):
            self.assertEqual(self.check_case(value=value)[-1], "fail:quantity")

    def test_review(self):
        for field in (dict(period=""), dict(citations=()), dict(value=""), dict(value="1 and 2350"),
                      dict(value="USD 2,35 million"), dict(value="nan"), dict(value="10 percentage points"),
                      dict(value="(--1)"), dict(citations=(("a", ""),))):
            self.assertTrue(self.check_case(**field)[-1].startswith("review:"))

    def test_percent_and_duration(self):
        self.assertEqual(parse("0.63")[-1], parse("6300 bps")[-1])
        self.assertEqual(parse("63%")[-1], parse("0.63×")[-1])
        self.assertEqual(parse("−3.7 days")[-1], parse("(88.8 hours)")[-1])

    def test_qualified_percent(self):
        for suffix in (" of revenue", " Year over Year"):
            self.assertEqual(parse("−14.5%" + suffix)[0], Decimal("-14.5"))
            self.assertEqual(parse("−14.5%" + suffix)[1:], parse("-1450 bps")[1:])
            self.assertEqual(parse("8%" + suffix)[1:], parse("0.08")[1:])

    def test_percent_keeps_ambiguous_phrases_out(self):
        for value in ("8% of earnings", "8% or 9% of revenue", "8% year over year in 2020",
                      "8 percentage points", "USD 8% of revenue", "8% of revenue growth"):
            self.assertIsNone(parse(value))

    def test_oracle_variants(self):
        a = Anchor("1", "test", "FOO", self.claim, self.target, "million")
        b = replace(a, company="BAR", claim=replace(self.claim, citations=(("BAR_2019_10K.pdf", "other"),)))
        rows = list(variants(a, b))
        self.assertEqual(len(set(c for _, c in rows)), 11)
        self.assertEqual([oracle(a, c) for _, c in rows], ["pass"] * 3 + ["fail"] * 6 + ["review"] * 2)
        # 重贴标签不能使未改动的样本成为反例。
        self.assertEqual(oracle(a, self.claim), "pass")

    def test_no_rounding_or_model_label_filter(self):
        gold = dict(id="1", split="dev", company="FOO", doc_name="FOO_2019_10K",
                    answer="$2350.00", question="FY2019 amount in USD millions?")
        material = dict(candidate_answer="FY2019 **USD 2349.7 million**", citation_support=False,
                        citation_context=dict(mapping_status="mapped", citations=[
                            dict(document_name=self.ref[0], content=self.ref[1])]))
        self.assertEqual(project(gold, material)[1], "not_exact")
        material["candidate_answer"] = "FY2019 **USD 2350 million**"
        self.assertEqual(project(gold, material)[1], "included")
        material["citation_context"]["mapping_status"] = "incomplete"
        self.assertEqual(project(gold, material)[1], "source_scope")
