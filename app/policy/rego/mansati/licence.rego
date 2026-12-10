# حالة الرخصة × فئة العملية (C11؛ Q-59، Q-71، Q-80، Q-140؛ DS-12.R005، DS-12.R007؛ T-018a).
# لكل إجراء فئة عملية واحدة، وحالة رخصة المستأجر تسمح بمجموعة فئات.
# حالة غير معروفة (null) ترفض كل شيء حتى القراءة (فشل مغلق).
# إجراءات licence_exempt (إيقاف الوكيل، Q-165) لا تحجبها حالة معروفة: إجراء أمان يقلّص القدرة.
package mansati.licence

tables := data.mansati.tables

denied := "unknown" if input.subject.license_state == null

denied := state if {
	state := input.subject.license_state
	state != null
	not input.action in tables.licence_exempt
	not tables.operations[input.action] in object.get(tables.enforcement, state, [])
}
