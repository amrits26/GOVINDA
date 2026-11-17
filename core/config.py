"""Load GOVINDA's explicit local YAML configuration."""

import os
from typing import Any, Dict, Optional

import yaml


REQUIRED_PAY_PLAN_KEYS = {
    "flat_per_unit",
    "front_end_commission_pct",
    "mini_deal_flat",
    "mini_threshold",
    "volume_bonus_tiers",
    "back_end_spiff_pct",
    "csi_bonus",
    "onstar_activation_bonus",
    "onstar_retention_bonus",
    "pack_default",
    "holdback_pct_of_invoice",
    "flat_stacks_on_mini",
}


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """Load a YAML mapping, defaulting to the repository's data/config.yaml."""
    if config_path is None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        config_path = os.path.join(project_root, "data", "config.yaml")

    with open(config_path, "r", encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)

    if not isinstance(config, dict):
        raise ValueError("Configuration root must be a YAML mapping")
    pay_plan = config.get("pay_plan")
    if not isinstance(pay_plan, dict):
        raise ValueError("Configuration must contain a pay_plan mapping")
    missing_keys = REQUIRED_PAY_PLAN_KEYS - pay_plan.keys()
    if missing_keys:
        raise ValueError(f"Pay plan is missing required keys: {', '.join(sorted(missing_keys))}")
    if not isinstance(pay_plan["volume_bonus_tiers"], list):
        raise ValueError("pay_plan.volume_bonus_tiers must be a list")
    if not isinstance(pay_plan["flat_stacks_on_mini"], bool):
        raise ValueError("pay_plan.flat_stacks_on_mini must be a boolean")
    for tier in pay_plan["volume_bonus_tiers"]:
        if not isinstance(tier, dict) or not {"units", "bonus"}.issubset(tier):
            raise ValueError("Each volume bonus tier must define units and bonus")
    assistant = config.get("assistant")
    if not isinstance(assistant, dict) or not isinstance(assistant.get("model"), str):
        raise ValueError("Configuration must define assistant.model")
    if not assistant["model"].strip():
        raise ValueError("assistant.model must not be empty")
    return config