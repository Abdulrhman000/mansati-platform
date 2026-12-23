# بوابة الترقية (C24، C21؛ DS-09.R013، A15؛ T-208): الشروط مجتمعة. عند الطلب (request) الدرجة وما
# معها، وعند التطبيق (apply) موافقة المشرف واعتماد الإدارة أيضاً، من شخصين غير الطالب.
# مدخل ناقص أو بشكل آخر يُرفض (فشل مغلق).
package mansati.promotion

next := {"L0": "L1", "L1": "L2", "L2": "L3", "L3": "L4"}

delegated := {"L3", "L4"}

well_formed if {
	input.stage in {"request", "apply"}
	is_string(input.from)
	is_string(input.to)
	is_number(input.threshold)
	input.threshold > 0
	is_string(input.requester)
	input.requester != ""
	every flag in [input.latest, input.fresh, input.dry_run, input.open_notice, input.delegation] {
		is_boolean(flag)
	}
	is_object(input.approvals)
}

# قاعدة مستقلة: حقل غائب داخل ``not`` مباشرة لا يعطي ``true`` بل يُسقط الشرط كله.
measured if is_number(input.score)

approvers := {id | some kind in ["supervisor", "management"]; id := input.approvals[kind]; is_string(id); id != ""}

approved_twice if {
	is_string(input.approvals.supervisor)
	is_string(input.approvals.management)
	input.approvals.supervisor != ""
	input.approvals.management != ""
}

separate if {
	count(approvers) == 2
	not input.requester in approvers
}

decision := {"allowed": false, "reason": "promotion_malformed"} if {
	not well_formed
} else := {"allowed": false, "reason": "not_one_step"} if {
	object.get(next, input.from, "") != input.to
} else := {"allowed": false, "reason": "score_not_measured"} if {
	not measured
} else := {"allowed": false, "reason": "score_not_current"} if {
	not all_true([input.latest, input.fresh])
} else := {"allowed": false, "reason": "score_below_threshold"} if {
	input.score < input.threshold
} else := {"allowed": false, "reason": "dry_run_missing"} if {
	input.dry_run == false
} else := {"allowed": false, "reason": "notice_open"} if {
	input.open_notice == true
} else := {"allowed": false, "reason": "delegation_missing"} if {
	input.to in delegated
	input.delegation == false
} else := {"allowed": false, "reason": "approval_missing"} if {
	input.stage == "apply"
	not approved_twice
} else := {"allowed": false, "reason": "approvers_not_separate"} if {
	input.stage == "apply"
	not separate
} else := {"allowed": true, "reason": "allowed"}

all_true(flags) if {
	every flag in flags { flag == true }
}

result := object.union(decision, {"revision": data.mansati.tables.revision})
