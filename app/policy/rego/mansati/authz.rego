# القرار خلف authorize(subject, action, resource, context) (C21، S10؛ DS-11.R010؛ T-018a).
# الترتيب جزء من العقد: الإجراء المجهول، ثم المستأجر، ثم فصل المهام، ثم المنحة، ثم الرخصة؛
# فمن لا صلاحية له لا يعرف شيئاً عن الرخصة (Q-141). Python يترجم كل رمز إلى سببه العربي.
package mansati.authz

import data.mansati.licence
import data.mansati.rbac
import data.mansati.scope

decision := {"allowed": false, "code": "unknown_action"} if {
	not rbac.known_action
} else := {"allowed": false, "code": "cross_tenant"} if {
	not scope.same_tenant
} else := {"allowed": false, "code": "separation_of_duties"} if {
	input.action in data.mansati.tables.separation_of_duties
	input.context.submitted_by == input.subject.user_id
} else := {"allowed": false, "code": "no_grant"} if {
	not rbac.granted
} else := {"allowed": false, "code": "license", "license_state": licence.denied} if {
	licence.denied
} else := {"allowed": true, "code": "granted", "granted": rbac.granted}

# الإصدار في النتيجة يتيح للمستدعي رفض قرار من حزمة بإصدار آخر.
result := object.union(decision, {"revision": data.mansati.tables.revision})
