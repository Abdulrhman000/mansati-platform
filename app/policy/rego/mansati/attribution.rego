# منع ازدواج الوفر (C31، C21؛ DS-07.R008؛ T-205). لا يُقبل قيد يطالب بعملية محتسبة في فترة تتقاطع مع
# فترته، ولا وفر مشترك لا يساوي مجموع حصص مساهميه الوفر نفسه تماماً. التواريخ ISO فترتيبها النصي ترتيبها الزمني. مدخل ناقص أو بشكل آخر يُرفض (فشل مغلق).
package mansati.attribution

claim := input.claim

valid(op) if {
	is_string(op.key)
	op.key != ""
	is_string(op.from)
	is_string(op.to)
	op.from <= op.to
}

well_formed if {
	count(claim.operations) > 0
	every op in claim.operations { valid(op) }
	is_array(input.counted)
	every op in input.counted { valid(op) }
	is_array(claim.splits)
	every s in claim.splits { valid_split(s) }
}

# بأصغر وحدة صحيحة، ومساهمان على الأقل: لا كسر يضيع ولا حصة سالبة تخفي زيادة.
valid_split(s) if {
	whole(s.saving)
	is_array(s.shares)
	count(s.shares) > 1
	every share in s.shares { whole(share) }
}

whole(n) if {
	is_number(n)
	n >= 0
	floor(n) == n
}

exceeds if {
	some s in claim.splits
	sum(s.shares) > s.saving
}

incomplete if {
	some s in claim.splits
	sum(s.shares) < s.saving
}

conflicts := {op.key |
	some op in claim.operations
	some taken in input.counted
	taken.key == op.key
	taken.from <= op.to
	op.from <= taken.to
}

decision := {"allowed": false, "reason": "attribution_malformed", "operations": []} if {
	not well_formed
} else := {"allowed": false, "reason": "double_count", "operations": sort(conflicts)} if {
	count(conflicts) > 0
} else := {"allowed": false, "reason": "shares_exceed_saving", "operations": []} if {
	exceeds
} else := {"allowed": false, "reason": "shares_incomplete", "operations": []} if {
	incomplete
} else := {"allowed": true, "reason": "allowed", "operations": []}

result := object.union(decision, {"revision": data.mansati.tables.revision})
