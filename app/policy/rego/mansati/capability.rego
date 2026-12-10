# capability_check (C15، S1، G-04؛ DS-09.R011، DS-12.R014؛ T-018e). الرفض افتراضي، والترتيب جزء
# من العقد: مخالفة الاستحقاق، ثم حالة الرخصة (task_start)، ثم الموصل، ثم القدرة خارج الباقة (مع
# أقرب باقة أعلى)، ثم غير المستحقة، ثم حزمتها غير مفعّلة، ثم المعطّلة، ثم نمط التفعيل، ثم العتبة.
#
# المدخل: الاستحقاق الفعلي (الرخصة ∩ الباقة ∩ لوحة المفاتيح) يحسبه Python من الرخصة الموقعة
# والكتالوج الموقع، ومعه إسقاط الكتالوج للترقية. مقارنة القراءة بالعتبة عشرية دقيقة في Python
# (input.signal.cmp = إشارة الفرق)، و Rego يقرر بها مع المقياس والاتجاه: لا حساب عشري هنا.
package mansati.capability

import data.mansati.tiers

tables := data.mansati.tables

ent := input.entitlement

inconsistent := ent.problem if {
	ent.problem != null
} else := "license_invalid" if {
	ent.tier == null
}

decision := {"allowed": false, "reason": reason} if {
	reason := inconsistent
} else := {"allowed": false, "reason": sprintf("license_%s", [ent.license_state])} if {
	not "task_start" in ent.operations
} else := connector_decision if {
	startswith(input.name, tables.connector_prefix)
} else := {"allowed": false, "reason": "outside_tier", "upgrade_tier": tiers.upgrade(ent.tier.rank, feature_tiers)} if {
	ent.outside_tier == true
} else := {"allowed": false, "reason": "not_entitled"} if {
	ent.capability == null
} else := {"allowed": false, "reason": "pack_not_enabled"} if {
	pack := split(input.name, ".")[0]
	pack in input.catalog.packs
	not pack in ent.packs
} else := {"allowed": false, "reason": "disabled"} if {
	ent.capability.enabled != true
} else := {"allowed": false, "reason": "activation_outside_tier"} if {
	not ent.capability.activation in ent.capability.activations
} else := {"allowed": false, "reason": "activation_mode"} if {
	not input.trigger in object.get(tables.triggers, ent.capability.activation, [])
} else := {"allowed": false, "reason": "threshold_not_crossed"} if {
	input.trigger == "threshold"
	not fires
} else := {"allowed": true, "reason": "allowed", "limit": ent.capability.monthly_token_cap}

connector := substring(input.name, count(tables.connector_prefix), -1)

connector_decision := {"allowed": true, "reason": "allowed"} if {
	connector in ent.tier.connectors
} else := {"allowed": false, "reason": "outside_tier", "upgrade_tier": tiers.upgrade(ent.tier.rank, connector_tiers)}

connector_tiers := {t.tier | some t in input.catalog.tiers; connector in t.connectors}

feature_tiers := {t.tier | some t in input.catalog.tiers; input.name in t.features}

fires if {
	rule := ent.capability.threshold
	rule != null
	input.signal != null
	input.signal.metric == rule.metric
	crossed(rule.direction, input.signal.cmp)
}

crossed("above", 1)

crossed("below", -1)

result := object.union(
	object.union({"upgrade_tier": null, "limit": null}, decision),
	{"revision": tables.revision},
)
