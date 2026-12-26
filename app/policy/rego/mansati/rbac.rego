# RBAC: الدور × الإجراء (ADR-003 §4) وفاعل النظام (C21، S10؛ DS-11.R010؛ T-018a).
# الجداول في data.mansati.tables، مولّدة من app/policy/authorize.py (python -m app.policy.bundle).
# الرفض افتراضي: لا قاعدة هنا تمنح شيئاً ضمناً.
package mansati.rbac

import data.mansati.scope

tables := data.mansati.tables

known_action if tables.operations[input.action]

# فاعل النظام (البوابة، والعامل) بلا منح: يملك إجراءات النظام، وإجراءات الأمان التي يملكها
# المستخدمون أيضاً (إيقاف الوكيل الآلي عند تعطيل مشرفه، Q-210).
granted := "system" if {
	input.subject.system == true
	input.action in tables.system_actions
}

granted := "system" if {
	input.subject.system == true
	input.action in tables.system_safety_actions
}

# المستخدم يملك الإجراء بأول منحة (بترتيب المدخل) يملك دورها الإجراء ويغطي نطاقها المورد؛
# والسبب يسميها "<الدور>:<نوع النطاق>" كما كان قرار Python.
granted := sprintf("%s:%s", [grant.role, grant.scope.kind]) if {
	input.subject.system == false
	first := min({i | some i, g in input.subject.grants; holds(g)})
	grant := input.subject.grants[first]
}

holds(grant) if {
	not tables.project_roles[input.action]
	input.action in tables.permissions[grant.role]
	scope.covers(grant.scope)
}

# إجراءات المشروع والمهمة (T-420): الدور يملك الإجراء، ودور الفاعل في المشروع يسمح به. نطاق المنحة لا
# يفتح شيئاً هنا ولا يغلقه: منحة على الجهة كلها بلا عضوية ← لا منحة، وكذلك غياب الحقل.
holds(grant) if {
	input.action in tables.permissions[grant.role]
	input.resource.project_role in tables.project_roles[input.action]
}

# منحة نطاق الإدارة تملك department_actions (org.manage) على وحدتها وما تحتها إن حملت صلاحية
# الهيكل الصريحة (Q-298 البند 3؛ T-101-cont3)، أياً كان دورها، والسبب يسميها بدورها كغيرها.
# غياب الحقل أو أي قيمة غير true ← لا منحة.
holds(grant) if {
	grant.manages_structure == true
	grant.scope.kind == "department"
	input.action in tables.department_actions
	scope.covers(grant.scope)
}

# إجراءات any_scope_actions (أسماء الأطر المنشورة، T-117) يملكها الدور بأي منحة له أياً كان نطاقها.
holds(grant) if {
	input.action in tables.any_scope_actions
	input.action in tables.permissions[grant.role]
}
