#!/usr/bin/env python3
"""构造虚构的安全整改责任单、保单与签账批次（演示/测试夹具）。

所有摘要都由固定字符串确定性生成，便于复核。检修条款用两位虚构检查员的
签名钥签过；归属册条目代表“经供货人确认”的摘要归属。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from museum_update.liability import sign_clause  # noqa: E402

CASES = ROOT / "cases"

JIA_LINE_READER = "JIA-LINE-0007"
JIA_LINE_CTRL = "JIA-LINE-0008"
YI_LINE_INDEX = "YI-LINE-0031"
JIA_LINE_COMP = "JIA-LINE-0042"
YI_LINE_COMP = "YI-LINE-0043"

INSPECTOR_A = "inspector-fictional-a"
INSPECTOR_B = "inspector-fictional-b"
INSPECTOR_KEYS = {
    INSPECTOR_A: "inspector-key-fictional-a-0001",
    INSPECTOR_B: "inspector-key-fictional-b-0002",
}


def digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# 确定性摘要：每个物料一个固定来源字符串。
D_READER = digest("fictional jia seal reader v1")
D_INDEX = digest("fictional yi seal index v1")
D_CTRL = digest("fictional jia control board v1")
D_STANDBY = digest("fictional jia standby reader (never took over)")
D_COMPOSITE = digest("fictional composite seal unit (two supplier lines)")
D_ORPHAN = digest("fictional unattributed seal part")


def entry(d: str, supplier: str, line: str, acknowledged: bool = True) -> dict:
    return {
        "digest": d,
        "supplier": supplier,
        "supplier_line": line,
        "acknowledged": acknowledged,
        "_source": None,
    }


def running(machine: str, slot: str, d: str, item: str) -> dict:
    return {"digest": d, "machine": machine, "slot": slot, "slot_role": "running", "item": item}


def standby(machine: str, slot: str, d: str, item: str, role: str = "standby") -> dict:
    return {"digest": d, "machine": machine, "slot": slot, "slot_role": role, "item": item}


def ledger(*items: dict) -> list:
    cleaned = []
    for item in items:
        row = {k: v for k, v in item.items() if k != "_source"}
        cleaned.append(row)
    return cleaned


def seal_clause() -> dict:
    return {
        "clause_id": "CLAUSE-SEAL-001",
        "signed_by": INSPECTOR_A,
        "workstations": [
            {
                "station": "seal-check",
                "groups": [
                    {"digests": [D_READER], "points": 6},
                    {"digests": [D_READER, D_INDEX], "points": 18},
                ],
            }
        ],
    }


def archive_clause() -> dict:
    """新条款：一处归档工位，合成件两行齐全才记 9 分。"""
    return {
        "clause_id": "CLAUSE-ARCHIVE-002",
        "signed_by": INSPECTOR_B,
        "workstations": [
            {
                "station": "archive-stack",
                "groups": [
                    {"digests": [D_COMPOSITE], "points": 9},
                ],
            }
        ],
    }


def policy(company: str, stations: list, deductible: int, paid: int) -> dict:
    return {
        "policy_id": "POLICY-COINSUR-001",
        "insurer": "fictional-co-insurance",
        "insured_company": company,
        "insured_workstations": stations,
        "deductible_points": deductible,
        "already_paid_points": paid,
    }


def build() -> None:
    CASES.mkdir(parents=True, exist_ok=True)

    # 1) 主案：两台供货人的件都在役；一处验封工位只取最高工分。
    #    甲还负责同槽第二件（控制板），另有一件仅备槽、尚未接班——不计入。
    seal_case = {
        "case_id": "CASE-SEAL-MAIN",
        "title": "验封工位整改责任单（甲乙两件在役）",
        "inventory": [
            running("D1", "a", D_READER, "reader"),
            running("D1", "a", D_INDEX, "index"),
            running("D1", "a", D_CTRL, "control"),
            standby("D1", "b", D_STANDBY, "standby-reader", role="standby"),
        ],
        "ledger": ledger(
            entry(D_READER, "jia", JIA_LINE_READER),
            entry(D_INDEX, "yi", YI_LINE_INDEX),
            entry(D_CTRL, "jia", JIA_LINE_CTRL),
            entry(D_STANDBY, "jia", JIA_LINE_READER),
        ),
        "clauses": [seal_clause()],
        "policy": policy("jia", ["seal-check"], deductible=10, paid=0),
        "inspector_keys": INSPECTOR_KEYS,
    }

    # 2) 退回旧槽：旧槽在役只有甲的验封件，两件补助无法触发。
    rollback_case = {
        "case_id": "CASE-SEAL-ROLLBACK",
        "title": "终端已退回旧槽：只剩甲的验封件",
        "inventory": [
            running("D1", "a", D_READER, "reader"),
            standby("D1", "b", D_INDEX, "index", role="trial"),
        ],
        "ledger": ledger(
            entry(D_READER, "jia", JIA_LINE_READER),
            entry(D_INDEX, "yi", YI_LINE_INDEX),
        ),
        "clauses": [seal_clause()],
        "policy": policy("jia", ["seal-check"], deductible=10, paid=0),
        "inspector_keys": INSPECTOR_KEYS,
    }

    # 3) 恢复最初在役件，只把甲的免赔改成 12。
    ded12_case = {
        "case_id": "CASE-SEAL-DEDUCTIBLE-12",
        "title": "恢复两件在役，仅将甲的免赔调为 12",
        "inventory": [
            running("D1", "a", D_READER, "reader"),
            running("D1", "a", D_INDEX, "index"),
            running("D1", "a", D_CTRL, "control"),
            standby("D1", "b", D_STANDBY, "standby-reader", role="standby"),
        ],
        "ledger": ledger(
            entry(D_READER, "jia", JIA_LINE_READER),
            entry(D_INDEX, "yi", YI_LINE_INDEX),
            entry(D_CTRL, "jia", JIA_LINE_CTRL),
            entry(D_STANDBY, "jia", JIA_LINE_READER),
        ),
        "clauses": [seal_clause()],
        "policy": policy("jia", ["seal-check"], deductible=12, paid=0),
        "inspector_keys": INSPECTOR_KEYS,
    }

    # 4) 待补：条款涉及的在役件没有获认可的归属——整张责任单退回待补。
    pending_case = {
        "case_id": "CASE-SEAL-PENDING",
        "title": "有实装件未获认归属：整单退回待补",
        "inventory": [
            running("D1", "a", D_READER, "reader"),
            running("D1", "a", D_INDEX, "index"),
            running("D1", "a", D_ORPHAN, "unknown-part"),
        ],
        "ledger": ledger(
            entry(D_READER, "jia", JIA_LINE_READER),
            entry(D_INDEX, "yi", YI_LINE_INDEX),
            entry(D_ORPHAN, "jia", JIA_LINE_CTRL, acknowledged=False),
        ),
        "clauses": [
            {
                "clause_id": "CLAUSE-ORPHAN-003",
                "signed_by": INSPECTOR_A,
                "workstations": [
                    {
                        "station": "orphan-check",
                        "groups": [
                            {"digests": [D_READER, D_ORPHAN], "points": 20},
                        ],
                    }
                ],
            }
        ],
        "inspector_keys": INSPECTOR_KEYS,
    }

    # 5) 合成件 + 新条款：两处工位（不同工位相加），合成件两条供货行号。
    composite_case = {
        "case_id": "CASE-COMPOSITE",
        "title": "两次不同供应行号的合成件 + 新归档条款",
        "inventory": [
            running("D2", "a", D_READER, "reader"),
            running("D2", "a", D_INDEX, "index"),
            running("D2", "a", D_COMPOSITE, "composite-seal-unit"),
        ],
        "ledger": ledger(
            entry(D_READER, "jia", JIA_LINE_READER),
            entry(D_INDEX, "yi", YI_LINE_INDEX),
            entry(D_COMPOSITE, "jia", JIA_LINE_COMP),
            entry(D_COMPOSITE, "yi", YI_LINE_COMP),
        ),
        "clauses": [seal_clause(), archive_clause()],
        "policy": policy("jia", ["seal-check", "archive-stack"], deductible=0, paid=0),
        "inspector_keys": INSPECTOR_KEYS,
    }

    for name, case in (
        ("seal-main", seal_case),
        ("seal-rollback", rollback_case),
        ("seal-deductible-12", ded12_case),
        ("seal-pending", pending_case),
        ("composite", composite_case),
    ):
        signed = dict(case)
        signed["clauses"] = [
            sign_clause(clause, INSPECTOR_KEYS[clause["signed_by"]])
            for clause in case["clauses"]
        ]
        path = CASES / f"{name}.json"
        path.write_text(json.dumps(signed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {path}")

    # 签账批次：把合成件责任单和新条款送进正式签账流程，附供货人查账钥。
    booking = {
        "booking_id": "BOOK-COMPOSITE-001",
        "by": "audit-seat",
        "case": json.loads((CASES / "composite.json").read_text(encoding="utf-8")),
        "access_keys": {
            "jia": "access-key-jia-7f3a",
            "yi": "access-key-yi-9c21",
        },
    }
    path = CASES / "booking-composite.json"
    path.write_text(json.dumps(booking, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {path}")

    # 待补批次也会走签账，验证退回不分配金额。
    booking_pending = {
        "booking_id": "BOOK-PENDING-001",
        "by": "audit-seat",
        "case": json.loads((CASES / "seal-pending.json").read_text(encoding="utf-8")),
        "access_keys": {"jia": "k-jia", "yi": "k-yi"},
    }
    path = CASES / "booking-pending.json"
    path.write_text(json.dumps(booking_pending, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {path}")


if __name__ == "__main__":
    build()
