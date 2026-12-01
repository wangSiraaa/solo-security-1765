"""安全整改责任分配、逐工位责任分解与共保保单核算。

本模块实现审计约定的“谁该在签收单上记多少责任”：

* 只看**一次实际接班时装在运行槽内**的组件摘要（``active_slot``）；
  尚未接班的试启槽/备槽一律排除。
* 把运行时摘要按“经供货人确认的摘要归属册”映射到供货人；
  若条款涉及的实装件没有获认可的归属，整张责任单退回待补，
  绝不把未知那一份挤给其他供货人。
* 检查员签过的检修条款列出具名工位、若干组组件摘要和工分；
  同一工位触发多项只取最高工分，不同工位相加。
* 供货人之间的事先分法使用**精确分数**的 Shapley 值：把本单涉及的
  实装供货人按每一种加入次序陆续列入，每一方记的是它带来的新增工分
  在所有次序里的等权平均。

所有金额与工分都用 :class:`fractions.Fraction` 精确计算，不经过浮点。
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from fractions import Fraction
from itertools import combinations
from math import factorial
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Set

from .errors import StateError, VerificationError
from .security import sign_payload, verify_signature

# 运行槽内的条目才计入；trial/standby 一律排除。
IN_SERVICE_ROLE = "running"
NON_SERVICE_ROLES = ("trial", "standby")


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def frac_str(value: Fraction | int | str) -> str:
    """把精确分数渲染为 ``12`` 或 ``35/3`` 形式的字符串。"""
    return str(Fraction(value))


def _entries_by_digest(ledger: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for entry in ledger:
        digest = entry.get("digest")
        if not isinstance(digest, str) or not digest:
            raise StateError("归属册条目缺少 digest")
        by[digest].append(entry)
    return by


def owners_of(by_digest: Dict[str, List[Dict[str, Any]]], digest: str) -> Optional[FrozenSet[str]]:
    """返回某摘要获认可的供货人集合；返回 ``None`` 表示归属未获认可。

    只要该摘要存在任何一条未确认（``acknowledged`` 非真）的条目，或根本
    没有条目，就视为未获认可——从严处理，避免把有争议的一份归给他人。
    """
    entries = by_digest.get(digest, [])
    if not entries:
        return None
    if not all(bool(entry.get("acknowledged")) for entry in entries):
        return None
    suppliers: Set[str] = set()
    for entry in entries:
        supplier = entry.get("supplier")
        if not isinstance(supplier, str) or not supplier:
            return None
        suppliers.add(supplier)
    if not suppliers:
        return None
    return frozenset(suppliers)


# ---------------------------------------------------------------------------
# “在役”来源：库存快照或控制器持久状态
# ---------------------------------------------------------------------------
def inservice_digests(inventory: Sequence[Dict[str, Any]]) -> Set[str]:
    return {
        item["digest"]
        for item in inventory
        if item.get("slot_role", IN_SERVICE_ROLE) == IN_SERVICE_ROLE
    }


def excluded_slots(inventory: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "digest": item["digest"],
            "machine": item.get("machine"),
            "slot": item.get("slot"),
            "slot_role": item.get("slot_role"),
            "item": item.get("item"),
        }
        for item in inventory
        if item.get("slot_role", IN_SERVICE_ROLE) != IN_SERVICE_ROLE
    ]


def inservice_digests_from_state(
    state: Dict[str, Any], machines: Optional[Iterable[str]] = None
) -> tuple[Set[str], List[Dict[str, Any]]]:
    """从控制器持久状态取“实际接班时装在运行槽内”的摘要。

    只读每台机器的 ``active_slot``；``trial_slot``（尚未接班的试启槽）和
    其他非现役槽都只作为排除项返回，不参与责任计算。
    """
    selected = None if machines is None else set(machines)
    digests: Set[str] = set()
    excluded: List[Dict[str, Any]] = []
    for machine_id, machine in state.get("machines", {}).items():
        if selected is not None and machine_id not in selected:
            continue
        active = machine.get("active_slot")
        for slot_name, slot in machine.get("slots", {}).items():
            slot_digests = list(slot.get("file_digests", {}).values())
            if slot_name == active:
                digests.update(slot_digests)
                continue
            role = "trial" if slot_name == machine.get("trial_slot") else "standby"
            excluded.append(
                {
                    "machine": machine_id,
                    "slot": slot_name,
                    "slot_role": role,
                    "generation": slot.get("generation"),
                    "status": slot.get("status"),
                    "digests": slot_digests,
                }
            )
    return digests, excluded


# ---------------------------------------------------------------------------
# 检修条款：工位触发
# ---------------------------------------------------------------------------
def flatten_stations(clauses: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    stations: Dict[str, Dict[str, Any]] = {}
    for clause in clauses:
        for station in clause.get("workstations", []):
            name = station.get("station")
            if not isinstance(name, str) or not name:
                raise StateError("检修条款工位缺少具名 station")
            if name in stations:
                raise StateError(f"检修条款工位重名: {name}")
            stations[name] = station
    return stations


def station_points(station: Dict[str, Any], active_digests: Set[str]) -> tuple[int, Optional[Dict[str, Any]]]:
    """同一工位取触发组中的最高工分；没有组全齐则为 0。"""
    best = 0
    best_group: Optional[Dict[str, Any]] = None
    for group in station.get("groups", []):
        group_digests = set(group.get("digests", []))
        if group_digests and group_digests.issubset(active_digests):
            points = int(group.get("points", 0))
            if points > best:
                best = points
                best_group = group
    return best, best_group


def verify_clauses(case: Dict[str, Any]) -> None:
    """核对检查员签过的检修条款；签名无效即拒绝整案。"""
    keys = case.get("inspector_keys", {})
    for clause in case.get("clauses", []):
        clause_id = clause.get("clause_id", "<未知>")
        signer = clause.get("signed_by")
        if not signer:
            raise VerificationError(f"检修条款 {clause_id} 缺少检查员签名人")
        if not clause.get("signature"):
            raise VerificationError(f"检修条款 {clause_id} 未签名")
        key = keys.get(signer)
        if key is None:
            raise VerificationError(f"缺少检查员 {signer} 的验证钥，无法核对条款 {clause_id}")
        if not verify_signature(key, clause):
            raise VerificationError(f"检修条款 {clause_id} 签名无效")


def sign_clause(clause: Dict[str, Any], key: str) -> Dict[str, Any]:
    """给检修条款签名（供演示/构造夹具使用）。"""
    body = {k: v for k, v in clause.items() if k != "signature"}
    body["signature"] = sign_payload(key, body)
    return body


# ---------------------------------------------------------------------------
# 精确 Shapley 值
# ---------------------------------------------------------------------------
def shapley_values(
    players: Sequence[str], value_fn
) -> Dict[str, Fraction]:
    """对特征函数 ``value_fn(S)`` 计算逐供货人的精确 Shapley 值。

    等价于“按每一种加入次序陆续列入，该方记新增工分，再对所有次序等权平均”。
    """
    players = list(players)
    n = len(players)
    result: Dict[str, Fraction] = {p: Fraction(0) for p in players}
    if n == 0:
        return result
    for player in players:
        others = [q for q in players if q != player]
        for r in range(n):
            weight = Fraction(factorial(r) * factorial(n - r - 1), factorial(n))
            for subset in combinations(others, r):
                coalition = frozenset(subset)
                delta = Fraction(value_fn(coalition | {player})) - Fraction(value_fn(coalition))
                result[player] += weight * delta
    return result


# ---------------------------------------------------------------------------
# 整案评估
# ---------------------------------------------------------------------------
def evaluate_case(
    case: Dict[str, Any],
    *,
    state: Optional[Dict[str, Any]] = None,
    machines: Optional[Iterable[str]] = None,
    verify_signatures: bool = True,
    prefer_state: bool = False,
) -> Dict[str, Any]:
    """评估一张责任单，返回可复核的具名总账、逐工位责任和保单结果。

    ``case`` 若含 ``inventory`` 则用之；``prefer_state`` 为真且给出 ``state``
    时改从控制器持久状态的实际运行槽推导在役摘要（排除试启/备槽）。
    """
    if verify_signatures:
        verify_clauses(case)

    use_state = state is not None and (prefer_state or case.get("inventory") is None)
    if use_state:
        inservice, excluded = inservice_digests_from_state(state, machines)
        inventory = []
    elif case.get("inventory") is not None:
        inventory = list(case["inventory"])
        inservice = inservice_digests(inventory)
        excluded = excluded_slots(inventory)
    else:
        raise StateError("责任单既没有 inventory，也没有可用的控制器状态")

    clauses = case.get("clauses", [])
    stations = flatten_stations(clauses)
    by_digest = _entries_by_digest(case.get("ledger", []))

    # 条款涉及的实装件中，凡归属未获认可者，整张责任单退回待补。
    clause_digests: Set[str] = set()
    for station in stations.values():
        for group in station.get("groups", []):
            clause_digests.update(group.get("digests", []))
    relevant = inservice & clause_digests
    unresolved = sorted(d for d in relevant if owners_of(by_digest, d) is None)

    result: Dict[str, Any] = {
        "case_id": case.get("case_id", ""),
        "title": case.get("title", ""),
        "inservice_digests": sorted(inservice),
        "excluded_slots": excluded,
        "stations": sorted(stations),
    }
    if unresolved:
        result.update(
            {
                "status": "pending",
                "pending_digests": unresolved,
                "message": "条款涉及的实装件没有获认可的归属：整张责任单退回待补",
            }
        )
        return result

    # 本单涉及的实装供货人（在役且归属可解析）。
    players: Set[str] = set()
    for digest in inservice:
        owners = owners_of(by_digest, digest)
        if owners:
            players.update(owners)
    player_list = sorted(players)

    def active_digests(coalition: FrozenSet[str]) -> Set[str]:
        active: Set[str] = set()
        for digest in inservice:
            owners = owners_of(by_digest, digest)
            if owners is not None and owners.issubset(coalition):
                active.add(digest)
        return active

    # 逐工位精确 Shapley；总责任为各工位责任之和（Shapley 对工位可加）。
    per_station: Dict[str, Dict[str, Fraction]] = {}
    for name, station in stations.items():
        per_station[name] = shapley_values(
            player_list,
            lambda coalition, station=station: station_points(
                station, active_digests(coalition)
            )[0],
        )

    supplier_totals: Dict[str, Fraction] = {p: Fraction(0) for p in player_list}
    for values in per_station.values():
        for player, value in values.items():
            supplier_totals[player] += value

    all_active = active_digests(frozenset(player_list))
    triggered_per_station = {
        name: station_points(station, all_active)[0] for name, station in stations.items()
    }
    triggered_total = sum(triggered_per_station.values())

    result.update(
        {
            "status": "ok",
            "players": player_list,
            "per_station": per_station,
            "supplier_totals": supplier_totals,
            "triggered_per_station": triggered_per_station,
            "triggered_total": triggered_total,
        }
    )

    policy = case.get("policy")
    if policy:
        result["insurance"] = compute_insurance(policy, per_station)
    return result


# ---------------------------------------------------------------------------
# 共保保单
# ---------------------------------------------------------------------------
def compute_insurance(
    policy: Dict[str, Any], per_station: Dict[str, Dict[str, Fraction]]
) -> Dict[str, Any]:
    """先合计受保工位记在受保公司的责任，再减免赔和已付，最低为零。"""
    company = policy.get("insured_company")
    if not company:
        raise StateError("保单缺少受保公司 insured_company")
    covered = list(policy.get("insured_workstations", []))
    rows: List[Dict[str, Any]] = []
    responsibility_sum = Fraction(0)
    for station in covered:
        value = per_station.get(station, {}).get(company, Fraction(0))
        responsibility_sum += value
        rows.append({"station": station, "responsibility": value})
    deductible = Fraction(policy.get("deductible_points", 0))
    already_paid = Fraction(policy.get("already_paid_points", 0))
    payout = responsibility_sum - deductible - already_paid
    if payout < 0:
        payout = Fraction(0)
    return {
        "policy_id": policy.get("policy_id", ""),
        "insurer": policy.get("insurer", ""),
        "insured_company": company,
        "insured_workstations": covered,
        "per_station": rows,
        "responsibility_sum": responsibility_sum,
        "deductible_points": deductible,
        "already_paid_points": already_paid,
        "payout_points": payout,
        "verifiable": True,
    }


# ---------------------------------------------------------------------------
# 指定加入次序下的工位解释
# ---------------------------------------------------------------------------
def explain_station(
    case: Dict[str, Any],
    order: Sequence[str],
    station_name: str,
    *,
    verify_signatures: bool = False,
) -> Dict[str, Any]:
    """解释一处工位在指定加入次序下为何触发、为何不增加。"""
    if verify_signatures:
        verify_clauses(case)
    inventory = case.get("inventory", [])
    inservice = inservice_digests(inventory)
    stations = flatten_stations(case.get("clauses", []))
    if station_name not in stations:
        raise StateError(f"未知工位: {station_name}")
    station = stations[station_name]
    by_digest = _entries_by_digest(case.get("ledger", []))

    players = sorted(
        {
            owner
            for digest in inservice
            for owner in (owners_of(by_digest, digest) or frozenset())
        }
    )
    if sorted(order) != players:
        raise StateError(
            f"指定加入次序必须恰好包含本案全部实装供货方: 期望 {players}，实际 {list(order)}"
        )

    def active_digests(coalition: FrozenSet[str]) -> Set[str]:
        active: Set[str] = set()
        for digest in inservice:
            owners = owners_of(by_digest, digest)
            if owners is not None and owners.issubset(coalition):
                active.add(digest)
        return active

    steps: List[Dict[str, Any]] = []
    previous = 0
    for index, player in enumerate(order, start=1):
        coalition = frozenset(order[:index])
        active = active_digests(coalition)
        points, matched = station_points(station, active)
        increment = points - previous

        satisfied = [
            {"digests": list(g["digests"]), "points": int(g["points"])}
            for g in station.get("groups", [])
            if set(g.get("digests", [])).issubset(active)
        ]
        incomplete: List[Dict[str, Any]] = []
        for group in station.get("groups", []):
            missing = set(group.get("digests", [])) - active
            if not missing:
                continue
            missing_owners = sorted(
                {
                    owner
                    for digest in missing
                    for owner in (owners_of(by_digest, digest) or frozenset())
                }
            )
            incomplete.append(
                {
                    "digests": list(group["digests"]),
                    "points": int(group["points"]),
                    "missing_digests": sorted(missing),
                    "missing_owners": missing_owners,
                }
            )

        if increment > 0:
            reason = (
                f"加入 {player} 后组 {list(matched['digests'])} 全齐，"
                f"工位由 {previous} 升到 {points}（新增 {increment}）"
            )
        elif points > 0:
            reason = (
                f"加入 {player} 后工位仍为 {points}：已满足的最高触发未变，"
                "新增件只满足不更高工分的组（同工位只取最高）"
            )
        else:
            reason = f"加入 {player} 后工位仍为 0：没有任何触发组因这一步全齐"

        steps.append(
            {
                "step": index,
                "added": player,
                "coalition": list(order[:index]),
                "active_digests": sorted(active),
                "station_points": points,
                "increment": increment,
                "triggered_group": (
                    {"digests": list(matched["digests"]), "points": int(matched["points"])}
                    if matched is not None and increment > 0
                    else None
                ),
                "satisfied_groups": satisfied,
                "incomplete_groups": incomplete,
                "why": reason,
            }
        )
        previous = points

    return {"station": station_name, "order": list(order), "steps": steps}


# ---------------------------------------------------------------------------
# 控制器上下文：原安装单、上次为何回退
# ---------------------------------------------------------------------------
def controller_context(state: Dict[str, Any], machine_id: str) -> Dict[str, Any]:
    try:
        machine = state["machines"][machine_id]
    except KeyError as exc:
        raise StateError(f"未知机器号: {machine_id}") from exc
    active = machine["active_slot"]
    active_slot = machine["slots"][active]
    inservice, excluded = inservice_digests_from_state(state, [machine_id])
    failures = machine.get("failures", [])
    last_failure = failures[-1] if failures else None
    rolled_back = machine.get("state") in (
        "rolled_back_gen5",
        "disabled_repair_required",
        "retired_stopped",
    )
    if last_failure:
        explanation = (
            f"第{last_failure['generation']}代在{last_failure['slot']}槽试启自检失败"
            f"（{last_failure.get('note') or '未注明'}）；"
            f"现役回到 {active} 槽第 {active_slot.get('generation')} 代，"
            "失败的试启槽按备槽排除，不计入在役责任。"
        )
    else:
        explanation = f"没有失败记录；现役为 {active} 槽第 {active_slot.get('generation')} 代。"
    return {
        "machine": machine_id,
        "state": machine.get("state"),
        "active_slot": active,
        "active_generation": active_slot.get("generation"),
        "original_order_id": active_slot.get("order_id"),
        "in_service_digests": sorted(inservice),
        "excluded_slots": excluded,
        "last_boot": machine.get("last_boot"),
        "last_failure": last_failure,
        "rolled_back": rolled_back,
        "rollback_explanation": explanation,
    }


# ---------------------------------------------------------------------------
# 正式签账：持久化并按供货人隔离查询
# ---------------------------------------------------------------------------
def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class BookingStore:
    """把责任单送入正式签账流程，并只允许供货人领取自己的账。"""

    SCHEMA = "museum-liability-bookings/v1"

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.path = self.root / "liability-bookings.json"

    def load(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return {"schema": self.SCHEMA, "bookings": {}}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, data: Dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def book(self, booking: Dict[str, Any], *, state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        booking_id = booking.get("booking_id")
        if not booking_id:
            raise StateError("签账批次缺少 booking_id")
        case = booking.get("case")
        if not isinstance(case, dict):
            raise StateError("签账批次缺少 case")

        result = evaluate_case(case, state=state, prefer_state=state is not None)
        access_keys = booking.get("access_keys", {})
        data = self.load()
        if booking_id in data["bookings"]:
            raise StateError(f"签账批次已存在: {booking_id}")

        if result["status"] == "pending":
            # 退回待补：记录状态但不计算、不分配任何金额。
            record = {
                "booking_id": booking_id,
                "case_id": result.get("case_id", ""),
                "by": booking.get("by", "audit-seat"),
                "status": "pending",
                "pending_digests": result.get("pending_digests", []),
                "message": result.get("message", ""),
                "ledgers": {},
                "access": {},
            }
            data["bookings"][booking_id] = record
            self._save(data)
            return record

        players = result.get("players", [])
        missing_keys = [p for p in players if not access_keys.get(p)]
        if missing_keys:
            raise StateError(f"签账缺少供货人查账钥: {missing_keys}")

        ledgers: Dict[str, Any] = {}
        for player in players:
            per_station = {
                station: frac_str(values.get(player, Fraction(0)))
                for station, values in result["per_station"].items()
            }
            ledgers[player] = {
                "supplier": player,
                "total": frac_str(result["supplier_totals"][player]),
                "per_station": per_station,
            }

        record = {
            "booking_id": booking_id,
            "case_id": result.get("case_id", ""),
            "by": booking.get("by", "audit-seat"),
            "status": "ok",
            "players": players,
            "triggered_total": str(result["triggered_total"]),
            "insurance": {
                key: (frac_str(value) if isinstance(value, Fraction) else value)
                for key, value in (result.get("insurance") or {}).items()
                if key not in ("per_station",)
            },
            "ledgers": ledgers,
            "access": {p: _key_hash(access_keys[p]) for p in players},
        }
        data["bookings"][booking_id] = record
        self._save(data)
        return record

    def fetch_ledger(self, booking_id: str, supplier: str, key: str) -> Dict[str, Any]:
        data = self.load()
        record = data["bookings"].get(booking_id)
        if record is None:
            raise StateError(f"没有此签账批次: {booking_id}")
        if record["status"] == "pending":
            return {
                "booking_id": booking_id,
                "supplier": supplier,
                "status": "pending",
                "pending_digests": record.get("pending_digests", []),
                "message": record.get("message", ""),
            }
        expected = record["access"].get(supplier)
        if expected is None:
            raise StateError(f"供货人 {supplier} 没有获准查此案")
        if _key_hash(key) != expected:
            raise StateError(f"查账钥不匹配：{supplier} 只能领取自己获准的账")
        return {"booking_id": booking_id, "supplier": supplier, "status": "ok", **record["ledgers"][supplier]}


# ---------------------------------------------------------------------------
# 输出：JSON 安全化与可读报告
# ---------------------------------------------------------------------------
def jsonable(value: Any) -> Any:
    if isinstance(value, Fraction):
        return frac_str(value)
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    return value


def format_result(result: Dict[str, Any]) -> str:
    lines: List[str] = []
    title = result.get("title") or "安全整改责任清单"
    lines.append(f"# {title}")
    lines.append(f"责任单: {result.get('case_id', '')}")
    lines.append(f"状态: **{result.get('status')}**")
    lines.append("")
    lines.append("在役摘要（实际接班时装在运行槽内的内容）:")
    for digest in result.get("inservice_digests", []):
        lines.append(f"  - {digest}")
    excluded = result.get("excluded_slots", [])
    if excluded:
        lines.append("已排除（尚未接班的试启/备槽，不计入）:")
        for item in excluded:
            role = item.get("slot_role")
            digest = item.get("digest") or ",".join(item.get("digests", []))
            where = ""
            if item.get("machine"):
                where = f"{item['machine']}/{item.get('slot')} "
            lines.append(f"  - {where}{role}: {digest}")
    lines.append("")

    if result.get("status") == "pending":
        lines.append(result.get("message", "整张责任单退回待补"))
        lines.append("待补归属的实装摘要:")
        for digest in result.get("pending_digests", []):
            lines.append(f"  - {digest}")
        return "\n".join(lines)

    players = result.get("players", [])
    lines.append(f"本单实装供货人: {', '.join(players)}")
    triggered = result.get("triggered_per_station", {})
    lines.append("逐工位整组触发工分:")
    for station, points in triggered.items():
        lines.append(f"  - {station}: {points}")
    lines.append(f"  合计: {result.get('triggered_total', 0)}")
    lines.append("")

    lines.append("逐工位责任（精确分数）:")
    station_names = list(result.get("per_station", {}).keys())
    header = "  工位".ljust(20) + "".join(p.ljust(10) for p in players)
    lines.append(header)
    for station in station_names:
        row = f"  {station}".ljust(20)
        values = result["per_station"][station]
        row += "".join(frac_str(values.get(p, Fraction(0))).ljust(10) for p in players)
        lines.append(row)
    total_row = "  合计".ljust(20) + "".join(
        frac_str(result["supplier_totals"][p]).ljust(10) for p in players
    )
    lines.append(total_row)
    lines.append("")

    insurance = result.get("insurance")
    if insurance:
        lines.append("共保保单（一工分对应一枚演练筹码）:")
        lines.append(
            f"  - 受保公司: {insurance['insured_company']}；受保工位: "
            f"{', '.join(insurance['insured_workstations']) or '无'}"
        )
        for row in insurance["per_station"]:
            lines.append(f"  - {row['station']} 记在受保公司的责任: {frac_str(row['responsibility'])}")
        lines.append(f"  - 受保工位责任合计: {frac_str(insurance['responsibility_sum'])}")
        lines.append(f"  - 免赔工分: {frac_str(insurance['deductible_points'])}")
        lines.append(f"  - 先前已付: {frac_str(insurance['already_paid_points'])}")
        lines.append(f"  - 本次应发（最低为零）: {frac_str(insurance['payout_points'])}")
    return "\n".join(lines)


def format_explanation(explanation: Dict[str, Any]) -> str:
    lines = [
        f"# 工位解释: {explanation['station']}",
        f"指定加入次序: {' → '.join(explanation['order'])}",
        "",
    ]
    for step in explanation["steps"]:
        lines.append(
            f"第 {step['step']} 步，列入 {step['added']}（小组 {', '.join(step['coalition'])}）："
            f"工位 {step['station_points']} 分，新增 {step['increment']}"
        )
        lines.append(f"  - {step['why']}")
    return "\n".join(lines)


def format_context(context: Dict[str, Any]) -> str:
    lines = [
        f"# 机器上下文: {context['machine']}",
        f"- 当前状态: {context['state']}",
        f"- 现役槽: {context['active_slot']} 第 {context['active_generation']} 代"
        f"（原安装单 {context['original_order_id']}）",
        f"- 上次开机: {context.get('last_boot')}",
        f"- 是否回退/停用: {'是' if context['rolled_back'] else '否'}",
        f"- 回退解释: {context['rollback_explanation']}",
        "- 按原安装单仍可对该机重做试启：使用控制器 boot 入口并显式指定槽位。",
        "- 在役摘要（仅运行槽）:",
    ]
    for digest in context["in_service_digests"]:
        lines.append(f"    - {digest}")
    if context["excluded_slots"]:
        lines.append("- 已排除的试启/备槽:")
        for item in context["excluded_slots"]:
            digest = ",".join(item.get("digests", []))
            lines.append(
                f"    - {item['machine']}/{item['slot']} {item['slot_role']} "
                f"第{item.get('generation')}代 status={item.get('status')}: {digest}"
            )
    return "\n".join(lines)
