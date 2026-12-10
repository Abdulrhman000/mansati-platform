# أقرب باقة أعلى لزر "ترقية الباقة" (C15؛ DS-09.R011، DS-12.R014؛ T-018e).
# الكتالوج الموقع يصل في المدخل (input.catalog) بعد التحقق من توقيعه في Python؛ Rego لا يقرأ ملفات.
package mansati.tiers

# الباقة الأدنى رتبة فوق rank من بين المرشحة (مجموعة معرّفات)؛ لا شيء ← null.
upgrade(rank, candidates) := tier if {
	ranks := {t.rank | some t in input.catalog.tiers; t.rank > rank; t.tier in candidates}
	count(ranks) > 0
	some t in input.catalog.tiers
	t.rank == min(ranks)
	tier := t.tier
} else := null
