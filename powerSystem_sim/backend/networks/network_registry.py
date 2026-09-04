"""Network registry: maps network ids to pandapower factories."""

from pandapower import networks as pn

REGISTRY = {
    "ieee57": {"name": "IEEE 57-bus", "factory": pn.case57},
    "ieee14": {"name": "IEEE 14-bus", "factory": pn.case14},
    "ieee30": {"name": "IEEE 30-bus", "factory": pn.case30},
    "ieee118": {"name": "IEEE 118-bus", "factory": pn.case118},
}

PRIMARY_NETWORK = "ieee57"


def list_networks() -> list[dict]:
    return [{"id": key, "name": value["name"]} for key, value in REGISTRY.items()]


def get_factory(network_id: str):
    if network_id not in REGISTRY:
        raise KeyError(f"Unknown network id '{network_id}'. Available: {list(REGISTRY)}")
    return REGISTRY[network_id]["factory"]
