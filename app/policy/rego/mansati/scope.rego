# عزل المستأجرين ونطاق المنحة (ADR-003 §4؛ C21، S10؛ DS-11.R010؛ T-018a).
# منحة بنطاق المستأجر تغطي كل موارده، ومنحة بنطاق معيار تغطي موارد ذلك المعيار فقط.
# لا عبور بين مستأجرين أبداً.
package mansati.scope

same_tenant if input.resource.tenant_id == input.subject.tenant_id

covers(s) if s.kind == "tenant"

covers(s) if {
	s.kind == "criterion"
	input.resource.criterion_id != null
	s.id == input.resource.criterion_id
}
