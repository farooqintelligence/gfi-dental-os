"""Deterministic policy and autonomy-tier evaluator for M3/M4 governed execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


TIER_RANK: dict[str, int] = {
    "L0": 0,
    "L1": 1,
    "L2": 2,
    "L3": 3,
    "L4": 4,
}

_HIGH_RISK_ACTIONS: frozenset[str] = frozenset(
    {
        "appointment.reschedule",
        "appointment.cancel",
        "recall.dispatch",
        "claim.submit",
        "connector.write_back",
    }
)

_MEDIUM_RISK_ACTIONS: frozenset[str] = frozenset(
    {
        "connector.sync",
        "exception.triage",
        "capacity.recover_draft",
    }
)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    decision: str  # "allow" | "require_approval" | "deny"
    risk_level: str  # "low" | "medium" | "high" | "critical"
    effective_tier: str
    reason: str
    approval_required: bool
    conditions: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "decision": self.decision,
            "risk_level": self.risk_level,
            "effective_tier": self.effective_tier,
            "reason": self.reason,
            "approval_required": self.approval_required,
            "conditions": list(self.conditions),
        }


def classify_action_risk(action_type: str) -> str:
    normalized = action_type.strip().lower()
    if normalized.startswith("phi.export") or normalized.startswith("billing.refund"):
        return "critical"
    if normalized in _HIGH_RISK_ACTIONS:
        return "high"
    if normalized in _MEDIUM_RISK_ACTIONS:
        return "medium"
    return "low"


def evaluate_policy(
    *,
    action_type: str,
    autonomy_tier: str = "L2",
    environment: str = "production",
    patient_consent_verified: bool = True,
    external_egress_allowed: bool = False,
    connector_healthy: bool = True,
    requires_approval_actions: list[str] | None = None,
) -> PolicyDecision:
    """Fail-closed policy evaluation for governed dental workflows."""
    action = action_type.strip().lower()
    tier = autonomy_tier.strip().upper()
    if tier not in TIER_RANK:
        return PolicyDecision(
            allowed=False,
            decision="deny",
            risk_level="critical",
            effective_tier="L0",
            reason=f"Unknown autonomy tier '{autonomy_tier}'",
            approval_required=True,
            conditions=["valid_autonomy_tier"],
        )

    risk = classify_action_risk(action)
    conditions: list[str] = []
    approval_list = {a.strip().lower() for a in (requires_approval_actions or [])}

    if action.startswith("external.") and not external_egress_allowed:
        return PolicyDecision(
            allowed=False,
            decision="deny",
            risk_level=risk,
            effective_tier=tier,
            reason="External AI/data egress is disabled by clinic or deployment policy",
            approval_required=True,
            conditions=["external_egress_enabled"],
        )

    if action in _HIGH_RISK_ACTIONS and not connector_healthy:
        return PolicyDecision(
            allowed=False,
            decision="deny",
            risk_level=risk,
            effective_tier=tier,
            reason="Connector health check is not active; mutating action blocked",
            approval_required=True,
            conditions=["connector_healthy"],
        )

    if risk in {"high", "critical"} and not patient_consent_verified:
        conditions.append("verified_patient_consent")

    if risk == "critical" or action in approval_list or (
        risk == "high" and TIER_RANK[tier] < TIER_RANK["L4"]
    ):
        conditions.append("human_approval_required")
        return PolicyDecision(
            allowed=True,
            decision="require_approval",
            risk_level=risk,
            effective_tier=tier,
            reason=f"Action '{action}' requires human-in-the-loop approval before execution",
            approval_required=True,
            conditions=conditions,
        )

    if tier == "L0" and risk != "low":
        return PolicyDecision(
            allowed=False,
            decision="deny",
            risk_level=risk,
            effective_tier=tier,
            reason="L0 observe-only tier cannot execute mutating actions",
            approval_required=False,
            conditions=["tier_upgrade"],
        )

    if environment == "production" and risk == "medium" and TIER_RANK[tier] < TIER_RANK["L2"]:
        conditions.append("human_approval_required")
        return PolicyDecision(
            allowed=True,
            decision="require_approval",
            risk_level=risk,
            effective_tier=tier,
            reason="Production medium-risk action requires approval below L2",
            approval_required=True,
            conditions=conditions,
        )

    return PolicyDecision(
        allowed=True,
        decision="allow",
        risk_level=risk,
        effective_tier=tier,
        reason="Action permitted under deterministic clinic policy",
        approval_required=False,
        conditions=conditions,
    )
