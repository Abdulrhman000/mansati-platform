package mansati.attribution_test

import data.mansati.attribution

op(key, from, to) := {"key": key, "from": from, "to": to}

check(claimed, counted) := object.remove(r, ["revision"]) if {
	r := attribution.result with input as {"claim": {"operations": claimed}, "counted": counted}
}

feb := op("procedure:p1", "2026-02-01", "2026-02-28")

# الحال المرفوضة في معيار القبول: وفر العملية نفسها في فترة متقاطعة محتسب من قبل.
test_the_same_saving_twice_is_refused if {
	check([feb, op("series:s1", "2026-02-01", "2026-02-28")], [op("procedure:p1", "2026-01-01", "2026-03-31")]) == {"allowed": false, "reason": "double_count", "operations": ["procedure:p1"]}
	check([feb], [op("procedure:p1", "2026-02-28", "2026-03-31")]).reason == "double_count"
}

test_another_period_or_operation_is_allowed if {
	check([feb], []) == {"allowed": true, "reason": "allowed", "operations": []}
	check([feb], [op("procedure:p1", "2026-03-01", "2026-03-31"), op("procedure:p2", "2026-02-01", "2026-02-28")]).allowed == true
}

test_a_malformed_claim_is_refused if {
	every claimed in [[], [op("", "2026-02-01", "2026-02-28")], [op("a", "2026-03-01", "2026-02-01")], [{"key": "a"}], null] {
		check(claimed, []) == {"allowed": false, "reason": "attribution_malformed", "operations": []}
	}
	check([feb], null).reason == "attribution_malformed"
	check([feb], [{"key": "a"}]).allowed == false
	attribution.result.allowed == false with input as {}
}

test_the_result_names_the_bundle if attribution.result.revision == data.mansati.tables.revision with input as {}
