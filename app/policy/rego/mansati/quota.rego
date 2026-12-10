# quota_check (C15، S1؛ DS-09.R011، DS-12.R014؛ T-018e): المستهلك + المطلوب ≤ حد الاستحقاق الفعلي
# (null = غير محدود)، وإلا quota_exceeded مع الحد وأقرب باقة أعلى يسع حدها الطلب. الرفض قبلها:
# مخالفة الاستحقاق، ثم حالة رخصة لا تسمح بالكتابة. نوع الحصة والأعداد السالبة يرفضها Python قبل
# السؤال (ValueError كما كان).
package mansati.quota

import data.mansati.tiers

ent := input.entitlement

requested := input.used + input.amount

limit := ent.quotas[input.kind]

decision := {"allowed": false, "reason": ent.problem} if {
	ent.problem != null
} else := {"allowed": false, "reason": sprintf("license_%s", [ent.license_state])} if {
	not "write" in ent.operations
} else := {"allowed": true, "reason": "allowed", "limit": limit} if {
	within(limit)
} else := {"allowed": false, "reason": "quota_exceeded", "upgrade_tier": tiers.upgrade(rank, fitting), "limit": limit}

within(bound) if bound == null

within(bound) if requested <= bound

rank := ent.tier.rank if {
	ent.tier != null
} else := -1

fitting := {t.tier | some t in input.catalog.tiers; within(object.get(t.limits, input.kind, 0))}

result := object.union(
	object.union({"upgrade_tier": null, "limit": null}, decision),
	{"revision": data.mansati.tables.revision},
)
