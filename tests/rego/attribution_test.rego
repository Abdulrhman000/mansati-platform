package mansati.attribution_test

import data.mansati.attribution

op(key, from, to) := {"key": key, "from": from, "to": to}

check(claimed, counted) := object.remove(r, ["revision"]) if {
	r := attribution.result with input as {"claim": {"operations": claimed, "splits": []}, "counted": counted}
}

shared(splits) := r.reason if {
	r := attribution.result with input as {"claim": {"operations": [feb], "splits": splits}, "counted": []}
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

# مساهمتان في عملية واحدة: مجموعهما الوفر نفسه، لا يزيد بأصغر وحدة ولا ينقص بها (DS-07.R008).
test_shares_add_up_to_the_saving if {
	shared([{"saving": 10050, "shares": [5025, 5025]}, {"saving": 50000, "shares": [16667, 16667, 16666]}]) == "allowed"
	shared([{"saving": 10050, "shares": [5025, 5026]}]) == "shares_exceed_saving"
	shared([{"saving": 10050, "shares": [5025, 5024]}]) == "shares_incomplete"
	shared([{"saving": 10, "shares": [5, 5]}, {"saving": 10, "shares": [10, 10]}]) == "shares_exceed_saving"
}

test_a_split_that_hides_a_share_is_refused if {
	every split in [{"saving": 10, "shares": [10]}, {"saving": 10, "shares": []}, {"saving": 10, "shares": [15, -5]}, {"saving": 10, "shares": [5.5, 4.5]}, {"saving": -10, "shares": [0, 0]}, {"saving": "10", "shares": [5, 5]}, {"shares": [5, 5]}, {"saving": 10}, null] {
		shared([split]) == "attribution_malformed"
	}
	attribution.result.reason == "attribution_malformed" with input as {"claim": {"operations": [feb]}, "counted": []}
}

test_the_result_names_the_bundle if attribution.result.revision == data.mansati.tables.revision with input as {}
