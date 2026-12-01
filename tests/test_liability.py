from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from museum_update import liability
from museum_update.errors import StateError, VerificationError

ROOT = Path(__file__).resolve().parent.parent


def dg(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


D_JIA = dg("jia seal reader")
D_YI = dg("yi seal index")
D_JIA2 = dg("jia control board")
D_STANDBY = dg("jia standby reader")
D_COMPOSITE = dg("composite seal unit")
D_ORPHAN = dg("orphan part")

INSPECTOR = "inspector-a"
INSPECTOR_KEYS = {INSPECTOR: "key-a-0001"}


def entry(digest, supplier, line, acknowledged=True):
    return {
        "digest": digest,
        "supplier": supplier,
        "supplier_line": line,
        "acknowledged": acknowledged,
    }


def running(machine, slot, digest, item):
    return {"digest": digest, "machine": machine, "slot": slot, "slot_role": "running", "item": item}


def standby(machine, slot, digest, item, role="standby"):
    return {"digest": digest, "machine": machine, "slot": slot, "slot_role": role, "item": item}


def seal_clause():
    return {
        "clause_id": "C-SEAL",
        "signed_by": INSPECTOR,
        "workstations": [
            {
                "station": "seal-check",
                "groups": [
                    {"digests": [D_JIA], "points": 6},
                    {"digests": [D_JIA, D_YI], "points": 18},
                ],
            }
        ],
    }


def signed(clause):
    return liability.sign_clause(clause, INSPECTOR_KEYS[INSPECTOR])


def base_case(**overrides):
    case = {
        "case_id": "CASE",
        "title": "t",
        "inventory": [
            running("D1", "a", D_JIA, "reader"),
            running("D1", "a", D_YI, "index"),
        ],
        "ledger": [entry(D_JIA, "jia", "L-jia"), entry(D_YI, "yi", "L-yi")],
        "clauses": [signed(seal_clause())],
        "inspector_keys": INSPECTOR_KEYS,
    }
    case.update(overrides)
    return case


class ShapleyExampleTests(unittest.TestCase):
    """复算题面给出的甲乙两件、验封工位 6/18 的例子。"""

    def test_seal_station_split_is_twelve_and_six(self):
        result = liability.evaluate_case(base_case())
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["supplier_totals"]["jia"], Fraction(12))
        self.assertEqual(result["supplier_totals"]["yi"], Fraction(6))
        self.assertEqual(result["triggered_total"], 18)

    def test_marginal_increments_per_order(self):
        case = signed_and_prepared = base_case()
        jia_first = liability.explain_station(case, ["jia", "yi"], "seal-check")
        increments = [s["increment"] for s in jia_first["steps"]]
        self.assertEqual(increments, [6, 12])
        yi_first = liability.explain_station(case, ["yi", "jia"], "seal-check")
        self.assertEqual([s["increment"] for s in yi_first["steps"]], [0, 18])

    def test_average_of_increments_equals_shapley(self):
        result = liability.evaluate_case(base_case())
        # jia 的两种次序新增 (6 + 18)/2 = 12；乙 (12 + 0)/2 = 6
        self.assertEqual((Fraction(6 + 18, 2)), result["supplier_totals"]["jia"])
        self.assertEqual((Fraction(12 + 0, 2)), result["supplier_totals"]["yi"])


class StationRuleTests(unittest.TestCase):
    def test_highest_group_only_per_station(self):
        points, group = liability.station_points(
            seal_clause()["workstations"][0], {D_JIA, D_YI}
        )
        self.assertEqual(points, 18)
        self.assertEqual(set(group["digests"]), {D_JIA, D_YI})

    def test_different_stations_add_up(self):
        archive = {
            "station": "archive-stack",
            "groups": [{"digests": [D_JIA2], "points": 5}],
        }
        case = base_case(
            inventory=[
                running("D1", "a", D_JIA, "reader"),
                running("D1", "a", D_YI, "index"),
                running("D1", "a", D_JIA2, "control"),
            ],
            ledger=[
                entry(D_JIA, "jia", "L-jia"),
                entry(D_YI, "yi", "L-yi"),
                entry(D_JIA2, "jia", "L-jia2"),
            ],
        )
        case["clauses"] = [
            signed(seal_clause()),
            signed(
                {
                    "clause_id": "C-ARCH",
                    "signed_by": INSPECTOR,
                    "workstations": [archive],
                }
            ),
        ]
        result = liability.evaluate_case(case)
        # seal: jia12/yi6; archive 仅甲触发,jia 拿满 5 → jia 17, yi 6
        self.assertEqual(result["supplier_totals"]["jia"], Fraction(17))
        self.assertEqual(result["supplier_totals"]["yi"], Fraction(6))
        self.assertEqual(result["triggered_total"], 23)

    def test_same_supplier_spans_multiple_stations(self):
        case = base_case(
            inventory=[
                running("D1", "a", D_JIA, "reader"),
                running("D1", "a", D_YI, "index"),
                running("D1", "a", D_JIA2, "control"),
            ],
            ledger=[
                entry(D_JIA, "jia", "L-jia"),
                entry(D_YI, "yi", "L-yi"),
                entry(D_JIA2, "jia", "L-jia2"),
            ],
        )
        case["clauses"] = [
            signed(seal_clause()),
            signed(
                {
                    "clause_id": "C-ARCH",
                    "signed_by": INSPECTOR,
                    "workstations": [
                        {"station": "archive-stack", "groups": [{"digests": [D_JIA2], "points": 5}]}
                    ],
                }
            ),
        ]
        result = liability.evaluate_case(case)
        self.assertEqual(result["per_station"]["seal-check"]["jia"], Fraction(12))
        self.assertEqual(result["per_station"]["archive-stack"]["jia"], Fraction(5))


class InServiceTests(unittest.TestCase):
    def test_standby_slot_excluded(self):
        case = base_case(
            inventory=[
                running("D1", "a", D_JIA, "reader"),
                running("D1", "a", D_YI, "index"),
                standby("D1", "b", D_STANDBY, "standby-reader"),
            ],
            ledger=[
                entry(D_JIA, "jia", "L-jia"),
                entry(D_YI, "yi", "L-yi"),
                entry(D_STANDBY, "jia", "L-jia"),
            ],
        )
        result = liability.evaluate_case(case)
        self.assertNotIn(D_STANDBY, result["inservice_digests"])
        self.assertEqual(result["supplier_totals"]["jia"], Fraction(12))
        self.assertEqual(len(result["excluded_slots"]), 1)

    def test_rollback_only_jia_six_no_double_subsidy(self):
        case = base_case(
            inventory=[
                running("D1", "a", D_JIA, "reader"),
                standby("D1", "b", D_YI, "index", role="trial"),
            ],
            policy={
                "insured_company": "jia",
                "insured_workstations": ["seal-check"],
                "deductible_points": 10,
                "already_paid_points": 0,
            },
        )
        result = liability.evaluate_case(case)
        self.assertEqual(result["supplier_totals"]["jia"], Fraction(6))
        self.assertEqual(result["supplier_totals"].get("yi", Fraction(0)), Fraction(0))
        self.assertEqual(result["insurance"]["payout_points"], Fraction(0))

    def test_controller_state_uses_active_slot_only(self):
        state = {
            "machines": {
                "D1": {
                    "active_slot": "a",
                    "trial_slot": "b",
                    "slots": {
                        "a": {"generation": 5, "status": "good", "file_digests": {"x": D_JIA}},
                        "b": {"generation": 6, "status": "written", "file_digests": {"y": D_YI}},
                    },
                }
            }
        }
        digests, excluded = liability.inservice_digests_from_state(state)
        self.assertEqual(digests, {D_JIA})
        self.assertEqual(excluded[0]["slot"], "b")
        self.assertEqual(excluded[0]["slot_role"], "trial")


class PendingGateTests(unittest.TestCase):
    def test_unacknowledged_owner_returns_whole_sheet(self):
        case = base_case(
            inventory=[
                running("D1", "a", D_JIA, "reader"),
                running("D1", "a", D_YI, "index"),
                running("D1", "a", D_ORPHAN, "unknown"),
            ],
            ledger=[
                entry(D_JIA, "jia", "L-jia"),
                entry(D_YI, "yi", "L-yi"),
                entry(D_ORPHAN, "jia", "L-x", acknowledged=False),
            ],
            clauses=[
                signed(
                    {
                        "clause_id": "C-ORPHAN",
                        "signed_by": INSPECTOR,
                        "workstations": [
                            {"station": "orphan-check", "groups": [{"digests": [D_JIA, D_ORPHAN], "points": 20}]}
                        ],
                    }
                )
            ],
        )
        result = liability.evaluate_case(case)
        self.assertEqual(result["status"], "pending")
        self.assertIn(D_ORPHAN, result["pending_digests"])
        self.assertNotIn("supplier_totals", result)

    def test_unknown_digest_is_pending_not_shifted(self):
        # 条款引用了一个根本没在在役清单里的摘要有归属缺失 → 不影响，
        # 但凡有在役件缺归属则整单退回。
        case = base_case(
            ledger=[entry(D_JIA, "jia", "L-jia")],  # D_YI 无归属条目
        )
        result = liability.evaluate_case(case)
        self.assertEqual(result["status"], "pending")
        self.assertEqual(result["pending_digests"], [D_YI])


class CompositeTests(unittest.TestCase):
    def test_joint_owned_digest_needs_both_suppliers(self):
        case = base_case(
            inventory=[
                running("D2", "a", D_JIA, "reader"),
                running("D2", "a", D_YI, "index"),
                running("D2", "a", D_COMPOSITE, "composite"),
            ],
            ledger=[
                entry(D_JIA, "jia", "L-jia"),
                entry(D_YI, "yi", "L-yi"),
                entry(D_COMPOSITE, "jia", "L-c1"),
                entry(D_COMPOSITE, "yi", "L-c2"),
            ],
        )
        case["clauses"] = [
            signed(seal_clause()),
            signed(
                {
                    "clause_id": "C-ARCHIVE",
                    "signed_by": INSPECTOR,
                    "workstations": [
                        {"station": "archive-stack", "groups": [{"digests": [D_COMPOSITE], "points": 9}]}
                    ],
                }
            ),
        ]
        result = liability.evaluate_case(case)
        self.assertEqual(result["per_station"]["archive-stack"]["jia"], Fraction(9, 2))
        self.assertEqual(result["per_station"]["archive-stack"]["yi"], Fraction(9, 2))
        self.assertEqual(result["supplier_totals"]["jia"], Fraction(12) + Fraction(9, 2))
        self.assertEqual(result["supplier_totals"]["yi"], Fraction(6) + Fraction(9, 2))


class InsuranceTests(unittest.TestCase):
    def test_payout_two_when_deductible_ten(self):
        case = base_case(
            policy={
                "insured_company": "jia",
                "insured_workstations": ["seal-check"],
                "deductible_points": 10,
                "already_paid_points": 0,
            }
        )
        result = liability.evaluate_case(case)
        self.assertEqual(result["insurance"]["responsibility_sum"], Fraction(12))
        self.assertEqual(result["insurance"]["payout_points"], Fraction(2))

    def test_payout_zero_when_deductible_twelve(self):
        case = base_case(
            policy={
                "insured_company": "jia",
                "insured_workstations": ["seal-check"],
                "deductible_points": 12,
                "already_paid_points": 0,
            }
        )
        result = liability.evaluate_case(case)
        self.assertEqual(result["insurance"]["payout_points"], Fraction(0))

    def test_deductible_and_paid_both_subtract_floor_zero(self):
        case = base_case(
            policy={
                "insured_company": "jia",
                "insured_workstations": ["seal-check"],
                "deductible_points": 8,
                "already_paid_points": 10,
            }
        )
        result = liability.evaluate_case(case)
        self.assertEqual(result["insurance"]["payout_points"], Fraction(0))


class SignatureTests(unittest.TestCase):
    def test_tampered_clause_rejected(self):
        case = base_case()
        case["clauses"][0]["workstations"][0]["groups"][1]["points"] = 99
        with self.assertRaises(VerificationError):
            liability.evaluate_case(case)

    def test_unsigned_clause_rejected(self):
        case = base_case()
        case["clauses"] = [seal_clause()]  # 未签名
        with self.assertRaises(VerificationError):
            liability.evaluate_case(case)


class BookingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = liability.BookingStore(Path(self.tmp.name) / "state")

    def tearDown(self):
        self.tmp.cleanup()

    def booking(self):
        return {
            "booking_id": "B1",
            "by": "audit-seat",
            "case": base_case(
                policy={
                    "insured_company": "jia",
                    "insured_workstations": ["seal-check"],
                    "deductible_points": 10,
                    "already_paid_points": 0,
                }
            ),
            "access_keys": {"jia": "key-jia", "yi": "key-yi"},
        }

    def test_book_and_fetch_own_ledger(self):
        record = self.store.book(self.booking())
        self.assertEqual(record["status"], "ok")
        self.assertEqual(record["ledgers"]["jia"]["total"], "12")
        self.assertEqual(record["ledgers"]["yi"]["total"], "6")
        jia = self.store.fetch_ledger("B1", "jia", "key-jia")
        self.assertEqual(jia["total"], "12")
        yi = self.store.fetch_ledger("B1", "yi", "key-yi")
        self.assertEqual(yi["total"], "6")

    def test_wrong_key_denied(self):
        self.store.book(self.booking())
        with self.assertRaises(StateError):
            self.store.fetch_ledger("B1", "yi", "key-jia")

    def test_unaccepted_supplier_denied(self):
        self.store.book(self.booking())
        with self.assertRaises(StateError):
            self.store.fetch_ledger("B1", "bogus", "whatever")

    def test_pending_booking_allocates_nothing(self):
        booking = self.booking()
        booking["case"] = base_case(
            inventory=[
                running("D1", "a", D_JIA, "reader"),
                running("D1", "a", D_YI, "index"),
                running("D1", "a", D_ORPHAN, "unknown"),
            ],
            ledger=[
                entry(D_JIA, "jia", "L-jia"),
                entry(D_YI, "yi", "L-yi"),
                entry(D_ORPHAN, "jia", "L-x", acknowledged=False),
            ],
            clauses=[
                signed(
                    {
                        "clause_id": "C-ORPHAN",
                        "signed_by": INSPECTOR,
                        "workstations": [
                            {"station": "orphan-check", "groups": [{"digests": [D_JIA, D_ORPHAN], "points": 20}]}
                        ],
                    }
                )
            ],
        )
        record = self.store.book(booking)
        self.assertEqual(record["status"], "pending")
        fetched = self.store.fetch_ledger("B1", "jia", "key-jia")
        self.assertEqual(fetched["status"], "pending")
        self.assertNotIn("total", fetched)

    def test_duplicate_booking_rejected(self):
        self.store.book(self.booking())
        with self.assertRaises(StateError):
            self.store.book(self.booking())


if __name__ == "__main__":
    unittest.main()
