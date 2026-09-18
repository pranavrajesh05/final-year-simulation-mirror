import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config  # noqa: E402
from backend.metrics.state import extract_state  # noqa: E402
from backend.networks.pglib import load_network  # noqa: E402
from backend.restoration.actions import (apply_action, island_headroom_mw, pickup_fraction,
                                         repair_candidates, switching_candidates)  # noqa: E402
from backend.restoration.engine import energy_not_served, run_restoration  # noqa: E402
from backend.restoration.verification import action_tier, gate, score  # noqa: E402
from backend.simulation.contingency import apply_contingencies, load_scenario  # noqa: E402
from backend.simulation.damage import simulate_damage  # noqa: E402
from backend.simulation.powerflow import run_ac  # noqa: E402
from backend.validation.crosscheck import v1_base_case, v2_opf_objective  # noqa: E402


def test_base_case_matches_pypower():
    assert v1_base_case()["passed"]


def test_opf_matches_published_pglib_baseline():
    assert v2_opf_objective()["passed"]


def test_healthy_state_is_clean():
    net = load_network()
    s = extract_state(net, run_ac(net))
    assert s["load_served_pct"] == pytest.approx(100.0)
    assert s["gate_voltage_violations"] == 0 and s["overloaded_branches"] == 0 and s["gen_limit_violations"] == 0
    assert 0.94 <= s["vmin_pu"] and s["vmax_pu"] <= 1.06 + 1e-6


def test_derating_reduces_rating():
    net = load_network()
    before = float(net.line.at[10, "max_i_ka"])
    apply_contingencies(net, {"contingencies": [{"component_type": "line", "id": 10, "status": "derated", "derate_pct": 30}]})
    assert float(net.line.at[10, "max_i_ka"]) == pytest.approx(0.7 * before)


def test_substation_outage_trips_incident_equipment():
    net = load_network()
    book = apply_contingencies(net, {"contingencies": [{"component_type": "bus", "id": 8, "status": "out"}]})
    assert book["bus:8"]["state"] == "damaged"
    assert book["gen:4"]["state"] == "tripped"
    assert not net.line.loc[(net.line.from_bus == 8) | (net.line.to_bus == 8), "in_service"].any()


def test_gate_rejects_new_overload_and_deenergization():
    net = load_network()
    pre = extract_state(net, run_ac(net))
    post = copy.deepcopy(pre)
    post["violations"] = {**pre["violations"], "thermal": {"line:3": 12.0}}
    assert any("thermal" in r for r in gate(pre, post))
    post2 = {**pre, "energized_buses": pre["energized_buses"] - 1}
    assert any("de-energization" in r for r in gate(pre, post2))


def test_black_start_filter_blocks_coal_unit_in_dark_area():
    net = load_network()
    book = apply_contingencies(net, {"contingencies": [
        {"component_type": "line", "id": i, "status": "out"} for i in (6, 7, 19)] + [
        {"component_type": "gen", "id": 4, "status": "out"}]})
    run_ac(net)
    book["gen:4"]["state"] = "tripped"
    net.bus.loc[8, "in_service"] = True
    cands, filtered = switching_candidates(net, book)
    assert not any(c["id"] == "restart_gen:gen:4" for c in cands)
    assert any(f["id"] == "restart_gen:gen:4" and "black-start" in f["reason"] for f in filtered)


def test_score_terms_match_hand_calculation():
    pre = {"served_mw": 500.0, "total_load_mw": 1000.0, "weighted_served_mw": 500.0, "weighted_total_mw": 1000.0,
           "energized_buses": 50, "total_buses": 50 + 7, "overloaded_branches": 2, "voltage_violations": 4,
           "converged": True}
    post = {"served_mw": 600.0, "weighted_served_mw": 600.0, "energized_buses": 53, "overloaded_branches": 1,
            "voltage_violations": 2, "converged": True}
    s = score(pre, post)
    w = config.SCORE_WEIGHTS
    expected = w["w1"] * 0.1 + w["w2"] * 3 / 57 + w["w3"] * 0.5 + w["w4"] * 2 / 57
    assert s["S"] == pytest.approx(expected, abs=1e-5)


def test_critical_load_outranks_a_larger_normal_load():
    """Priority tier: a critical feeder is ranked before a bigger normal feeder."""
    net = load_network()
    run_ac(net)
    small_critical, big_normal = 23, 8          # LD31 (5.8 MW) vs LD12 (377 MW)
    net.load.at[small_critical, "priority"] = config.CRITICAL_PRIORITY
    net.load.at[big_normal, "priority"] = 1
    a = {"kind": "reconnect_load", "element_id": small_critical}
    b = {"kind": "reconnect_load", "element_id": big_normal}
    assert action_tier(net, a) < action_tier(net, b)


def test_priority_weighted_score_prefers_critical_load():
    pre = {"served_mw": 0.0, "total_load_mw": 100.0, "weighted_served_mw": 0.0, "weighted_total_mw": 300.0,
           "energized_buses": 10, "total_buses": 10, "overloaded_branches": 0, "voltage_violations": 0,
           "converged": True}
    critical = {"served_mw": 10.0, "weighted_served_mw": 30.0, "energized_buses": 10,
                "overloaded_branches": 0, "voltage_violations": 0, "converged": True}
    normal = {"served_mw": 10.0, "weighted_served_mw": 10.0, "energized_buses": 10,
              "overloaded_branches": 0, "voltage_violations": 0, "converged": True}
    assert score(pre, critical)["S"] > score(pre, normal)["S"]


def test_cold_load_pickup_is_limited_by_island_headroom():
    """A pickup is sized so the cold-load demand fits the island's spare capacity."""
    net = load_network()
    run_ac(net)
    idx = 8                                      # LD12, 377 MW
    bus = int(net.load.at[idx, "bus"])
    from backend.simulation.emergency import _set_load_frac

    _set_load_frac(net, idx, 0.0)
    run_ac(net)
    headroom = island_headroom_mw(net, bus)
    frac = pickup_fraction(net, idx, bus)
    nominal = float(net.load.at[idx, "p_nominal"])
    assert frac * nominal * config.COLD_LOAD_MULTIPLIER <= headroom + 1e-6
    assert 0 < frac <= 1


def test_unrepairable_component_never_becomes_a_repair_job():
    net = load_network()
    book = apply_contingencies(net, {"contingencies": [
        {"component_type": "trafo", "id": 0, "status": "out", "repairable": False}]})
    assert book["trafo:0"]["repairable"] is False
    assert not any(r["key"] == "trafo:0" for r in repair_candidates(net, book))


def test_time_sliced_kpis_match_the_curve():
    from backend.restoration.engine import kpis, served_at

    curve = [{"t_h": 0.0, "served_mw": 500.0, "critical_served_mw": 0.0},
             {"t_h": 5.0, "served_mw": 800.0, "critical_served_mw": 50.0},
             {"t_h": 30.0, "served_mw": 1000.0, "critical_served_mw": 50.0}]
    initial = {"load_served_pct": 50.0, "served_mw": 500.0}
    final = {"load_served_pct": 100.0, "served_mw": 1000.0, "total_load_mw": 1000.0, "energized_buses": 57,
             "total_buses": 57, "losses_mw": 10.0, "voltage_violations": 0, "critical_total_mw": 50.0,
             "critical_served_pct": 100.0}
    k = kpis(curve, 1000.0, initial, final, [])
    assert served_at(curve, 6) == 800.0
    assert k["served_pct_at_6h"] == pytest.approx(80.0)
    assert k["served_pct_at_24h"] == pytest.approx(80.0)
    assert k["served_pct_at_72h"] == pytest.approx(100.0)


def test_energy_not_served_accounting():
    curve = [{"t_h": 0.0, "served_mw": 600.0}, {"t_h": 2.0, "served_mw": 800.0}, {"t_h": 5.0, "served_mw": 1000.0}]
    assert energy_not_served(curve, 1000.0, 10.0) == pytest.approx(400 * 2 + 200 * 3)


def test_plan_is_deterministic_and_verified():
    damage = simulate_damage(load_scenario("S4"))
    a = run_restoration(damage, "ac_only", with_snapshots=False)
    b = run_restoration(damage, "ac_only", with_snapshots=False)
    assert [s["action"]["id"] for s in a["steps"]] == [s["action"]["id"] for s in b["steps"]]
    assert a["stop_reason"].startswith(("fully restored", "restored as far as possible",
                                        "no further action passes the physics gate"))
    for s in a["steps"]:
        st = s["state"]
        assert st["converged"] and st["overloaded_branches"] == 0 and st["gate_voltage_violations"] == 0


def test_islands_get_independent_references():
    net = load_network()
    net.line.loc[[6, 7, 19], "in_service"] = False
    assert run_ac(net)
    s = extract_state(net, True)
    assert s["islands"] == 2 and s["energized_buses"] == 57
    assert int(net.gen.slack.sum()) == 2
