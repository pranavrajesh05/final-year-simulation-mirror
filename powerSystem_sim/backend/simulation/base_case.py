"""Base-case snapshot: preserve the pristine healthy network."""

from __future__ import annotations

import copy

import pandapower as pp


def capture_base_case(net: pp.pandapowerNet) -> pp.pandapowerNet:
    """Return a deep copy representing the untouched healthy network."""
    return copy.deepcopy(net)
