package mansati.promotion_test

import data.mansati.promotion

base := {
	"stage": "apply", "from": "L0", "to": "L1", "score": 80, "threshold": 70,
	"latest": true, "fresh": true, "dry_run": true, "open_notice": false, "delegation": false,
	"requester": "r", "approvals": {"supervisor": "s", "management": "m"},
}

reason(change) := r.reason if {
	r := promotion.result with input as object.union(object.remove(base, ["approvals"]), object.union({"approvals": base.approvals}, change))
}

without(field) := r.reason if {
	r := promotion.result with input as object.remove(base, [field])
}

test_all_conditions_together_are_allowed if reason({}) == "allowed"

# الحال المرفوضة في معيار القبول: درجة وحدها، أو موافقة وحدها.
test_a_score_alone_is_refused if {
	r := promotion.result with input as object.union(object.remove(base, ["approvals"]), {"approvals": {}})
	r.allowed == false
	r.reason == "approval_missing"
	one := promotion.result with input as object.union(object.remove(base, ["approvals"]), {"approvals": {"management": "m"}})
	one.reason == "approval_missing"
}

test_approvals_alone_are_refused if {
	reason({"score": null}) == "score_not_measured"
	reason({"score": 69.99}) == "score_below_threshold"
	reason({"latest": false}) == "score_not_current"
	reason({"fresh": false}) == "score_not_current"
}

test_approvers_are_two_and_not_the_requester if {
	reason({"approvals": {"supervisor": "m"}}) == "approvers_not_separate"
	reason({"requester": "s"}) == "approvers_not_separate"
	reason({"requester": "m"}) == "approvers_not_separate"
}

test_l3_and_l4_need_a_delegation if {
	reason({"from": "L2", "to": "L3"}) == "delegation_missing"
	reason({"from": "L3", "to": "L4"}) == "delegation_missing"
	reason({"from": "L2", "to": "L3", "delegation": true}) == "allowed"
}

test_other_conditions if {
	reason({"to": "L2"}) == "not_one_step"
	reason({"from": "L4", "to": "L4"}) == "not_one_step"
	reason({"dry_run": false}) == "dry_run_missing"
	reason({"open_notice": true}) == "notice_open"
	reason({"stage": "request", "requester": "s"}) == "allowed"
}

test_a_missing_or_malformed_input_is_refused if {
	every field in object.keys(base) - {"score"} {
		without(field) == "promotion_malformed"
	}
	without("score") == "score_not_measured"
	reason({"threshold": 0}) == "promotion_malformed"
	reason({"dry_run": "yes"}) == "promotion_malformed"
}
