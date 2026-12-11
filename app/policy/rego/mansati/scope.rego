# عزل المستأجرين ونطاق المنحة (ADR-003 §4؛ C21، S10؛ DS-11.R010؛ T-018a).
# منحة بنطاق المستأجر تغطي كل موارده، ومنحة بنطاق معيار تغطي موارد ذلك المعيار فقط، ومنحة بنطاق
# إدارة تغطي موارد الوحدة وما تحتها فقط (Q-180؛ DS-02.R001؛ T-102a): resource.unit_path وحدة المورد
# ثم آباؤها، ومورد بلا مسار (null) لا تغطيه منحة إدارة.
# لا عبور بين مستأجرين أبداً.
package mansati.scope

same_tenant if input.resource.tenant_id == input.subject.tenant_id

covers(s) if s.kind == "tenant"

covers(s) if {
	s.kind == "criterion"
	input.resource.criterion_id != null
	s.id == input.resource.criterion_id
}

covers(s) if {
	s.kind == "department"
	is_array(input.resource.unit_path)
	some unit in input.resource.unit_path
	unit == s.id
}
