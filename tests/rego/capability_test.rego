# اختبارات Rego لقرار القدرة والحصة (T-018e؛ C15؛ DS-09.R011، DS-12.R014).
# التكافؤ الكامل مع Python في tests/integration/test_capability_opa_parity.py؛ هنا الترتيب والحدود.
package mansati.capability_test

import data.mansati.capability
import data.mansati.quota

catalog := {
	"packs": ["bpr", "excellence"],
	"tiers": [
		{"tier": "pilot", "rank": 0, "features": ["excellence.draft"], "connectors": ["files"], "limits": {"users": 5, "active_agents": 3, "monthly_tokens": 10, "tenants": 0, "packs": 1}},
		{"tier": "core", "rank": 1, "features": ["excellence.draft", "analysis.deep_gap"], "connectors": ["files", "erp"], "limits": {"users": null, "active_agents": 15, "monthly_tokens": 100, "tenants": 0, "packs": 1}},
		{"tier": "gov", "rank": 2, "features": ["excellence.draft", "analysis.deep_gap", "analysis.scenarios"], "connectors": ["files", "erp"], "limits": {"users": null, "active_agents": null, "monthly_tokens": null, "tenants": 0, "packs": null}},
	],
}

deep_gap := {"enabled": true, "activation": "threshold", "activations": ["on_demand", "threshold"], "monthly_token_cap": 50, "threshold": {"metric": "csat", "direction": "below"}}

ent(overrides) := object.union(
	{
		"problem": null, "license_state": "active", "operations": ["read", "task_start", "write"],
		"tier": {"tier": "pilot", "rank": 0, "connectors": ["files"]}, "packs": ["excellence"],
		"quotas": {"users": 5, "active_agents": 3, "monthly_tokens": 10, "tenants": 1, "packs": 1},
		"outside_tier": false, "capability": deep_gap,
	},
	overrides,
)

cap(name, trigger, signal, e) := r if {
	r := capability.result with input as {"name": name, "trigger": trigger, "signal": signal, "entitlement": e, "catalog": catalog}
}

quo(kind, amount, used, e) := r if {
	r := quota.result with input as {"kind": kind, "amount": amount, "used": used, "entitlement": e, "catalog": catalog}
}

test_threshold_fires_only_when_crossed_in_its_direction if {
	cap("analysis.deep_gap", "threshold", {"metric": "csat", "cmp": -1}, ent({})).allowed == true
	cap("analysis.deep_gap", "threshold", {"metric": "csat", "cmp": -1}, ent({})).limit == 50
	cap("analysis.deep_gap", "threshold", {"metric": "csat", "cmp": 0}, ent({})).reason == "threshold_not_crossed"
	cap("analysis.deep_gap", "threshold", {"metric": "nps", "cmp": -1}, ent({})).reason == "threshold_not_crossed"
	cap("analysis.deep_gap", "threshold", null, ent({})).reason == "threshold_not_crossed"
}

test_trigger_outside_the_mode_is_refused if {
	cap("analysis.deep_gap", "schedule", null, ent({})).reason == "activation_mode"
}

test_problem_comes_before_everything if {
	r := cap("connector.files", "on_demand", null, ent({"problem": "packs_exceed_tier", "operations": []}))
	r == {"allowed": false, "reason": "packs_exceed_tier", "upgrade_tier": null, "limit": null, "revision": data.mansati.tables.revision}
}

test_licence_state_before_the_capability if {
	cap("analysis.deep_gap", "on_demand", null, ent({"license_state": "expired", "operations": ["read"]})).reason == "license_expired"
}

test_connector_outside_tier_names_the_nearest_upgrade if {
	cap("connector.erp", "on_demand", null, ent({})).upgrade_tier == "core"
	cap("connector.files", "on_demand", null, ent({})).allowed == true
	cap("connector.data_diode", "on_demand", null, ent({})).upgrade_tier == null
}

test_capability_outside_tier_names_the_nearest_upgrade if {
	r := cap("analysis.scenarios", "on_demand", null, ent({"outside_tier": true, "capability": null}))
	r.reason == "outside_tier"
	r.upgrade_tier == "gov"
}

test_not_entitled_disabled_and_pack if {
	cap("analysis.other", "on_demand", null, ent({"capability": null})).reason == "not_entitled"
	cap("bpr.draft", "on_demand", null, ent({})).reason == "pack_not_enabled"
	cap("analysis.deep_gap", "on_demand", null, ent({"capability": object.union(deep_gap, {"enabled": false})})).reason == "disabled"
	cap("analysis.deep_gap", "on_demand", null, ent({"capability": object.union(deep_gap, {"activation": "lean"})})).reason == "activation_outside_tier"
}

test_quota_under_at_and_over_the_limit if {
	quo("active_agents", 1, 1, ent({})).allowed == true
	quo("active_agents", 1, 2, ent({})).allowed == true
	r := quo("active_agents", 1, 3, ent({}))
	r == {"allowed": false, "reason": "quota_exceeded", "upgrade_tier": "core", "limit": 3, "revision": data.mansati.tables.revision}
	quo("active_agents", 13, 3, ent({})).upgrade_tier == "gov"
}

test_unlimited_quota_and_tenants_has_no_upgrade if {
	quo("users", 1, 100000, ent({"quotas": {"users": null}})).allowed == true
	quo("tenants", 1, 1, ent({})).upgrade_tier == null
}

test_quota_needs_write_and_a_consistent_licence if {
	quo("users", 1, 0, ent({"operations": ["read"], "license_state": "clock_rollback"})).reason == "license_clock_rollback"
	quo("users", 1, 0, ent({"problem": "license_invalid", "tier": null})).reason == "license_invalid"
}
