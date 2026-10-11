import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.integration.mapper import event_summary, generate_mapping_batch, load_exposure_bundle  # noqa: E402
from backend.networks.pglib import load_network  # noqa: E402
from backend.simulation.contingency import apply_contingencies  # noqa: E402


def test_eloor_bundle_keeps_evidence_honest():
    summary = event_summary()
    assert summary["eligible_assets"] == 2
    assert summary["direct_transformer_count"] == 0
    assert {asset.rsplit(".", 1)[-1] for asset in summary["eligible_asset_ids"]} == {"15030", "15033"}


def test_aggregate_transformers_are_not_scenario_eligible():
    bundle = load_exposure_bundle()
    transformers = [
        feature["properties"] for feature in bundle["features"]
        if feature["properties"]["asset_role"] == "distribution_transformer"
    ]
    assert transformers
    assert all(not item["scenario_eligible"] for item in transformers)
    assert all("aggregate" in item["exclusion_reason"] for item in transformers)


def test_mapping_is_seeded_balanced_and_traceable():
    left = generate_mapping_batch("expected", 6, 7)
    right = generate_mapping_batch("expected", 6, 7)
    assert [item["proxy_line_ids"] for item in left["mappings"]] == [
        item["proxy_line_ids"] for item in right["mappings"]
    ]
    assert {item["criticality_stratum"] for item in left["mappings"]} == {"low", "medium", "high"}
    for mapping in left["mappings"]:
        assert mapping["pair_relation"] in {"parallel", "adjacent_shared_bus"}
        assert len(set(mapping["proxy_line_ids"])) == 2
        for contingency in mapping["scenario"]["contingencies"]:
            assert contingency["source_asset_ids"]
            assert contingency["mapping_batch_id"] == left["batch_id"]
            assert contingency["exposure_evidence"] == "EXACT_GEOMETRY"


def test_traceability_survives_contingency_injection():
    scenario = generate_mapping_batch("conservative", 1, 7)["mappings"][0]["scenario"]
    book = apply_contingencies(load_network(), scenario)
    entry = next(iter(book.values()))
    assert entry["source_event_id"] == "KERALA_ELOOR_2026_08_09"
    assert entry["source_asset_ids"]
    assert entry["damage_rule_id"] == "PARALLEL_CORRIDOR_CONSERVATIVE_V1"
