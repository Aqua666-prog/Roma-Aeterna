#!/usr/bin/env python3
from __future__ import annotations

import ast
import copy
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULE = ROOT / "roma_economy.py"

spec = importlib.util.spec_from_file_location("roma_economy", MODULE)
assert spec and spec.loader
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)


class Player:
    def __init__(self) -> None:
        self.gold = 1000
        self.grain = 600
        self.turn = 1
        self.unrest = 0
        self.economy = {}
        self.provinces = [
            {"name": "Latium", "wealth": 3, "unrest": 0, "romanization": 25, "tax_regime": "census"},
            {"name": "Campania", "wealth": 4, "unrest": 0, "romanization": 25, "tax_regime": "census"},
        ]


CONTEXT = {
    "province_count": 2,
    "provinces": [
        {
            "name": "Latium", "wealth": 3, "city_count": 15, "city_population": 639,
            "agriculture": 1.04, "mining": 0.275, "manufacturing": 1.9975,
            "construction": 0.3525, "commerce": 2.44, "romanization": 25,
            "unrest": 0, "garrison": 0, "economic_policy": "core",
            "war_damage": 0.0, "occupation_progress": 1.0,
        },
        {
            "name": "Campania", "wealth": 4, "city_count": 15, "city_population": 661,
            "agriculture": 1.42, "mining": 0.30, "manufacturing": 2.0325,
            "construction": 0.3975, "commerce": 2.44, "romanization": 25,
            "unrest": 0, "garrison": 0, "economic_policy": "core",
            "war_damage": 0.0, "occupation_progress": 1.0,
        },
    ],
    "base_revenue": 80,
    "state_domain_income": 16,
    "legion_count": 1,
    "legion_force_limit": 2,
    "legion_quality_index": 1.0,
    "trade_pacts": 0,
    "trade_route_income": 0,
    "rare_resource_income": 0,
    "caravan_income": 0,
    "special_gold_income": 0,
    "special_grain_income": 0,
    "fleet_upkeep": 0,
    "auxiliary_upkeep": 0,
    "artillery_upkeep": 0,
    "garrison_upkeep": 0,
    "municipal_building_upkeep": 0,
    "tribute_income": 0,
    "tribute_paid": 0,
    "effective_unrest": 0,
    "senate_rep": 50,
    "people_rep": 50,
    "urbanization_hint": 0.28,
    "slave_ratio_hint": 0.16,
}

checks: list[tuple[str, bool, str]] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    checks.append((name, bool(condition), detail))


player = Player()
state = E.ensure_economy_state(player, CONTEXT)
check("new state version", state["version"] == E.ECONOMY_VERSION, str(state["version"]))

# Preview must not touch treasury.
before = player.gold
report = E.preview_turn(player, CONTEXT)
check("preview preserves treasury", player.gold == before, f"{before} -> {player.gold}")
check("provincial tax is positive", report["revenues"]["direct_tax"] > 0, str(report["revenues"]["direct_tax"]))
check("budget identity", report["overall_balance"] == report["revenue_total"] - report["expense_total"])

# Laffer curve has an internal maximum.
laffer = []
for rate in (0.15, 0.35, 0.65):
    state["tax_rate"] = rate
    laffer.append(E.preview_turn(player, CONTEXT)["revenues"]["direct_tax"])
check("Laffer internal maximum", laffer[1] > laffer[0] and laffer[1] > laffer[2], str(laffer))
state["tax_rate"] = 0.24

# Tax regimes should differ and expose their trade-offs.
regime_rows = {}
for regime in E.PROVINCE_TAX_REGIMES:
    E.set_province_tax_regime(player, "Latium", regime)
    regime_rows[regime] = E.province_tax_report(player, CONTEXT)[0]
check("tax regimes differ", len({round(row["net_tax"], 3) for row in regime_rows.values()}) >= 4)
check("light regime grows faster", regime_rows["light"]["growth_effect"] > regime_rows["heavy"]["growth_effect"])
check("requisition raises unrest", regime_rows["requisition"]["unrest_effect"] > regime_rows["census"]["unrest_effect"])
E.set_province_tax_regime(player, "Latium", "census")

# Twenty real turns: displayed balance must equal actual treasury delta.
turn_errors = []
for turn in range(1, 21):
    player.turn = turn
    preview = E.preview_turn(player, CONTEXT)
    old_gold = player.gold
    E.apply_turn(player, CONTEXT)
    delta = player.gold - old_gold
    last = player.economy["last_statement"]
    if delta != preview["overall_balance"] or delta != last["cash_change_after_financing"]:
        turn_errors.append((turn, delta, preview["overall_balance"], last["cash_change_after_financing"]))
check("20-turn treasury reconciliation", not turn_errors, str(turn_errors[:3]))

# Huge treasury produces a visible management expense, not hidden disappearance.
player.gold = 250_000
late = E.preview_turn(player, CONTEXT)
check("large treasury has visible expense", late["expenditures"]["treasury_management"] > 0, str(late["expenditures"]["treasury_management"]))

# Minting raises prices gradually.
player2 = Player()
E.ensure_economy_state(player2, CONTEXT)
base_price = player2.economy["price_level"]
E.mint_currency(player2, 2000)
for turn in range(1, 5):
    player2.turn = turn
    E.apply_turn(player2, CONTEXT)
check("minting raises price level", player2.economy["price_level"] > base_price, f"{base_price:.3f}->{player2.economy['price_level']:.3f}")
check("minting is not hyperinflationary", player2.economy["price_level"] < 1.5, f"{player2.economy['price_level']:.3f}")

# Outside spending rejects insufficient funds.
player3 = Player()
failed = E.apply_cash_transaction(player3, -999_999, "test", CONTEXT)
check("cash transaction checks funds", failed.get("ok") is False and player3.gold == 1000, str(failed))

# Compatibility reports.
check("five sectors", set(report["sectors"]["output"]) == set(E.SECTOR_KEYS))
check("labor shares sum to one", abs(sum(report["sectors"]["labor_shares"].values()) - 1.0) < 1e-8)
check("glossary remains compatible", len(E.economic_glossary(player, CONTEXT)) >= 350)
check("glossary audit", not E.glossary_audit(player, CONTEXT), str(E.glossary_audit(player, CONTEXT)[:3]))
check("module invariants", not E.audit_invariants(player, CONTEXT), str(E.audit_invariants(player, CONTEXT)))
check("trial balance", E.trial_balance(player)["balanced"] is True)

# Autopilot itself must never assign player.gold.
tree = ast.parse(MODULE.read_text(encoding="utf-8"))
autopilot_gold_writes = []
apply_turn_gold_writes = []
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in {"run_economy_autopilot", "apply_turn"}:
        for sub in ast.walk(node):
            if isinstance(sub, (ast.Assign, ast.AugAssign)):
                targets = sub.targets if isinstance(sub, ast.Assign) else [sub.target]
                for target in targets:
                    if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "player" and target.attr == "gold":
                        (autopilot_gold_writes if node.name == "run_economy_autopilot" else apply_turn_gold_writes).append(sub.lineno)
check("autopilot never writes treasury", not autopilot_gold_writes, str(autopilot_gold_writes))
check("one regular treasury write", len(apply_turn_gold_writes) == 1, str(apply_turn_gold_writes))

passed = sum(ok for _, ok, _ in checks)
for name, ok, detail in checks:
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}" + (f": {detail}" if detail else ""))
print(f"\n{passed}/{len(checks)} checks passed")
raise SystemExit(0 if passed == len(checks) else 1)
