# حالة الرخصة × فئة العملية (C11؛ Q-59، Q-71، Q-80، Q-140؛ DS-12.R005، DS-12.R007؛ T-018a).
# لكل إجراء فئة عملية واحدة، وحالة رخصة المستأجر تسمح بمجموعة فئات.
# حالة غير معروفة (null) ترفض كل شيء حتى القراءة (فشل مغلق)، عدا licence_exempt.
# إجراءات licence_exempt (إيقاف الوكيل، وإيقاف التشغيل T-437) لا تحجبها أي حالة، معروفة (Q-165) أو مجهولة (Q-209):
# إجراء أمان يقلّص القدرة، وتعطّل خدمة الرخص لا يمنعه.
package mansati.licence

tables := data.mansati.tables

denied := "unknown" if {
	input.subject.license_state == null
	not input.action in tables.licence_exempt
}

denied := state if {
	state := input.subject.license_state
	state != null
	not input.action in tables.licence_exempt
	not tables.operations[input.action] in object.get(tables.enforcement, state, [])
}
