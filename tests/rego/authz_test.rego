# اختبارات Rego لحزمة السياسات (T-018a؛ C21 "اختبارات Rego للحزم"؛ DS-11.R010).
# التشغيل: opa test app/policy/rego tests/rego  (بصورة OPA المعتمدة؛ انظر وصف PR T-018)
package mansati.authz_test

import data.mansati.authz

admin := {"role": "system_admin", "scope": {"kind": "tenant", "id": ""}}

reviewer_c12 := {"role": "reviewer", "scope": {"kind": "criterion", "id": "1.2"}}

owner := {"role": "criterion_owner", "scope": {"kind": "tenant", "id": ""}}

req(action, grants, state, criterion) := {
	"action": action,
	"subject": {"user_id": "u1", "tenant_id": "t1", "system": false, "license_state": state, "grants": grants},
	"resource": {"type": "thing", "tenant_id": "t1", "id": "r1", "criterion_id": criterion},
	"context": {"submitted_by": null},
}

sys_req(action, state) := object.union(req(action, [], state, null), {"subject": {"user_id": "00000000-0000-0000-0000-000000000000", "tenant_id": "t1", "system": true, "license_state": state, "grants": []}})

decide(i) := r if {
	r := authz.result with input as i
}

test_admin_reads_users if {
	decide(req("user.read", [admin], "active", null)) == {"allowed": true, "code": "granted", "granted": "system_admin:tenant", "revision": data.mansati.tables.revision}
}

test_unknown_action_is_denied_first if {
	decide(req("user.delete_everything", [admin], "active", null)).code == "unknown_action"
}

test_missing_action_is_unknown if {
	i := json.remove(req("user.read", [admin], "active", null), ["action"])
	decide(i).code == "unknown_action"
}

test_cross_tenant_is_denied_before_grants if {
	i := json.patch(req("user.read", [admin], "active", null), [{"op": "replace", "path": "/resource/tenant_id", "value": "t2"}])
	decide(i).code == "cross_tenant"
}

test_no_grants_no_access if {
	decide(req("user.read", [], "active", null)) == {"allowed": false, "code": "no_grant", "revision": data.mansati.tables.revision}
}

test_admin_cannot_approve_evidence if {
	decide(req("evidence.approve", [admin], "active", "1.2")).code == "no_grant"
}

test_criterion_scope_covers_its_criterion_only if {
	decide(req("evidence.approve", [reviewer_c12], "active", "1.2")).granted == "reviewer:criterion"
	decide(req("evidence.approve", [reviewer_c12], "active", "9.9")).code == "no_grant"
	decide(req("evidence.approve", [reviewer_c12], "active", null)).code == "no_grant"
}

test_first_covering_grant_in_input_order_names_the_reason if {
	decide(req("criterion.read", [reviewer_c12, owner], "active", "1.2")).granted == "reviewer:criterion"
	decide(req("criterion.read", [owner, reviewer_c12], "active", "1.2")).granted == "criterion_owner:tenant"
	decide(req("criterion.read", [reviewer_c12, owner], "active", "9.9")).granted == "criterion_owner:tenant"
}

test_separation_of_duties if {
	i := json.patch(req("evidence.reject", [reviewer_c12], "active", "1.2"), [{"op": "replace", "path": "/context/submitted_by", "value": "u1"}])
	decide(i).code == "separation_of_duties"
	j := json.patch(i, [{"op": "replace", "path": "/context/submitted_by", "value": "u2"}])
	decide(j).allowed == true
}

test_unknown_licence_denies_even_reads if {
	decide(req("user.read", [admin], null, null)) == {"allowed": false, "code": "license", "license_state": "unknown", "revision": data.mansati.tables.revision}
}

test_expired_keeps_reads_and_renewal_only if {
	decide(req("user.read", [admin], "expired", null)).allowed == true
	decide(req("license.manage", [admin], "expired", null)).allowed == true
	decide(req("user.create", [admin], "expired", null)).license_state == "expired"
}

test_invalid_keeps_renewal_only if {
	decide(req("license.manage", [admin], "invalid", null)).allowed == true
	decide(req("user.read", [admin], "invalid", null)).license_state == "invalid"
}

test_an_unlisted_licence_state_denies if {
	decide(req("user.read", [admin], "bogus", null)).license_state == "bogus"
}

test_licence_is_not_revealed_without_permission if {
	decide(req("user.create", [], "expired", null)).code == "no_grant"
}

test_system_subject_holds_system_actions_only if {
	decide(sys_req("model.generate", "active")).granted == "system"
	decide(sys_req("user.read", "active")).code == "no_grant"
	decide(sys_req("model.generate", "expired")).license_state == "expired"
	decide(sys_req("job.run.export", "expired")).allowed == true
}

test_user_roles_never_hold_system_actions if {
	decide(req("model.generate", [admin, owner, reviewer_c12], "active", "1.2")).code == "no_grant"
}

test_grants_of_system_subject_are_ignored if {
	i := json.patch(sys_req("user.read", "active"), [{"op": "replace", "path": "/subject/grants", "value": [admin]}])
	decide(i).code == "no_grant"
}

test_without_tables_the_result_is_undefined if {
	not authz.result with input as req("user.read", [admin], "active", null) with data.mansati.tables as {}
}

# Q-165 (T-026a) و Q-209 (T-028): إيقاف الوكيل إجراء أمان لا تحجبه أي حالة رخصة، ولا المجهولة.
test_agent_suspend_is_licence_exempt if {
	decide(req("agent.suspend", [admin], "expired", null)).allowed == true
	decide(req("agent.suspend", [admin], "clock_rollback", null)).allowed == true
	decide(req("agent.suspend", [admin], "invalid", null)).allowed == true
	decide(req("agent.manage", [admin], "expired", null)).license_state == "expired"
	decide(req("agent.suspend", [admin], null, null)).allowed == true
}

# Q-209: الاستثناء لإيقاف الوكيل وحده؛ كل إجراء آخر يبقى فشلاً مغلقاً في الحالة المجهولة.
test_unknown_licence_denies_every_other_action if {
	every action in object.keys(data.mansati.tables.operations) - {"agent.suspend", "run.stop"} {
		decide(req(action, [admin, owner, reviewer_c12], null, "1.2")).allowed == false
	}
	decide(req("agent.manage", [admin], null, null)).license_state == "unknown"
	decide(req("agent.suspend", [owner], null, null)).code == "no_grant"
}

# Q-210: فاعل النظام يملك إيقاف الوكيل (الإيقاف الآلي عند تعطيل المشرف) في كل حالة رخصة، ولا يملك
# غيره من إجراءات الوكلاء.
test_system_subject_holds_agent_suspend if {
	every state in ["active", "grace", "expired", "clock_rollback", "invalid", null] {
		decide(sys_req("agent.suspend", state)).granted == "system"
	}
	decide(sys_req("agent.manage", "active")).code == "no_grant"
	decide(sys_req("agent.register", "active")).code == "no_grant"
}

# نطاق الإدارة (Q-180، Q-240؛ DS-02.R001؛ T-102a): المنحة تغطي المورد إن كانت وحدتها في مسار وحدته.
dept := "11111111-1111-1111-1111-111111111111"

reader_dept := {"role": "criterion_owner", "scope": {"kind": "department", "id": dept}}

in_unit(i, path) := json.patch(i, [{"op": "add", "path": "/resource/unit_path", "value": path}])

test_department_scope_covers_its_subtree_only if {
	base := req("org.read", [reader_dept], "active", null)
	decide(in_unit(base, [dept])).granted == "criterion_owner:department"
	decide(in_unit(base, ["22222222-2222-2222-2222-222222222222", dept])).granted == "criterion_owner:department"
	decide(in_unit(base, ["22222222-2222-2222-2222-222222222222"])).code == "no_grant"
	decide(in_unit(base, [])).code == "no_grant"
	decide(in_unit(base, null)).code == "no_grant"
	decide(base).code == "no_grant"
}

test_department_scope_does_not_match_a_criterion_with_the_same_id if {
	decide(req("org.read", [reader_dept], "active", dept)).code == "no_grant"
	c := {"role": "criterion_owner", "scope": {"kind": "criterion", "id": dept}}
	decide(in_unit(req("org.read", [c], "active", null), [dept])).code == "no_grant"
}

test_department_scope_keeps_tenant_and_licence_checks if {
	base := in_unit(req("org.read", [reader_dept], "active", null), [dept])
	decide(json.patch(base, [{"op": "replace", "path": "/resource/tenant_id", "value": "t2"}])).code == "cross_tenant"
	decide(in_unit(req("org.import", [reader_dept], "active", null), [dept])).code == "no_grant"
	decide(in_unit(req("org.read", [reader_dept], null, null), [dept])).license_state == "unknown"
}

# T-101-cont (الحزمة 1.8.0): org.manage لواجهات الكتابة (Q-248) بنطاق الإدارة على وحدة المورد،
# و org.personal.read لكشف أسماء الأشخاص (Q-235) لمدير النظام وحده.
manager_dept := object.union(reader_dept, {"manages_structure": true})

test_org_manage_follows_the_department_scope if {
	base := req("org.manage", [manager_dept], "active", null)
	decide(in_unit(base, ["22222222-2222-2222-2222-222222222222", dept])).granted == "criterion_owner:department"
	decide(in_unit(base, ["22222222-2222-2222-2222-222222222222"])).code == "no_grant"
	decide(base).code == "no_grant"
	decide(req("org.manage", [admin], "active", null)).granted == "system_admin:tenant"
	decide(req("org.manage", [owner], "active", null)).code == "no_grant"
	decide(in_unit(req("org.manage", [manager_dept], "expired", null), [dept])).license_state == "expired"
}

test_org_personal_read_is_admin_only if {
	decide(req("org.personal.read", [admin], "active", null)).granted == "system_admin:tenant"
	decide(req("org.personal.read", [admin], "expired", null)).granted == "system_admin:tenant"
	decide(req("org.personal.read", [owner], "active", null)).code == "no_grant"
	decide(in_unit(req("org.personal.read", [reader_dept], "active", null), [dept])).code == "no_grant"
	r := {"role": "reviewer", "scope": {"kind": "tenant", "id": ""}}
	decide(req("org.personal.read", [r], "active", null)).code == "no_grant"
}

# محرك الأطر (C3، T-104؛ DS-03.R027): القراءة لكل الأدوار، ومنحة المعيار تقرأ بند معيارها وحده؛
# التحرير والاستخراج والنشر لمدير النظام، والنشر ليس لفاعل النظام (لا نشر آلي).
test_framework_read_by_role_and_criterion_scope if {
	decide(req("framework.read", [owner], "active", null)).granted == "criterion_owner:tenant"
	decide(req("framework.read", [reviewer_c12], "active", "1.2")).granted == "reviewer:criterion"
	decide(req("framework.read", [reviewer_c12], "active", "1.3")).code == "no_grant"
	decide(req("framework.read", [reviewer_c12], "active", null)).code == "no_grant"
	decide(req("framework.read", [reader_dept], "active", null)).code == "no_grant"
	decide(req("framework.read", [owner], "expired", null)).allowed == true
}

test_framework_changes_are_admin_only_and_human if {
	decide(req("framework.publish", [admin], "active", null)).allowed == true
	decide(req("framework.publish", [owner], "active", null)).code == "no_grant"
	decide(req("framework.manage", [reviewer_c12], "active", "1.2")).code == "no_grant"
	decide(sys_req("framework.publish", "active")).allowed == false
	decide(req("framework.extract", [admin], "expired", null)).allowed == false
	decide(req("framework.manage", [admin], "expired", null)).allowed == false
}

# سجل الأدلة (C4، T-106؛ DS-06.R007): القفل والبديل لمالك المعيار، وكشف الحقول الشخصية للمراجع، كلها
# بنطاق المعيار؛ مدير النظام وفاعل النظام لا يملكان شيئاً منها، والبت بفصل المهام.
owner_c12 := {"role": "criterion_owner", "scope": {"kind": "criterion", "id": "FW:1.2"}}

test_evidence_lock_and_replace_are_the_owners_in_scope if {
	decide(req("evidence.lock", [owner_c12], "active", "FW:1.2")).granted == "criterion_owner:criterion"
	decide(req("evidence.replace", [owner_c12], "active", "FW:1.2")).allowed == true
	decide(req("evidence.lock", [owner_c12], "active", "FW:1.3")).code == "no_grant"
	decide(req("evidence.lock", [admin], "active", null)).code == "no_grant"
	decide(req("evidence.replace", [reviewer_c12], "active", "1.2")).code == "no_grant"
	decide(sys_req("evidence.lock", "active")).allowed == false
	decide(req("evidence.lock", [owner_c12], "expired", "FW:1.2")).allowed == false
}

# T-106-cont (الحزمة 1.12.0، Q-277): فك القفل لمالك المعيار بنطاقه كالقفل، والربط (Q-276) كما كان.
test_evidence_unlock_and_link_are_the_owners_in_scope if {
	every action in ["evidence.unlock", "evidence.link"] {
		decide(req(action, [owner_c12], "active", "FW:1.2")).granted == "criterion_owner:criterion"
		decide(req(action, [owner_c12], "active", "FW:1.3")).code == "no_grant"
		decide(req(action, [admin], "active", null)).code == "no_grant"
		decide(req(action, [reviewer_c12], "active", "1.2")).code == "no_grant"
		decide(sys_req(action, "active")).allowed == false
		decide(req(action, [owner_c12], "expired", "FW:1.2")).allowed == false
	}
}

test_evidence_personal_read_is_the_reviewers_in_scope if {
	decide(req("evidence.personal.read", [reviewer_c12], "active", "1.2")).granted == "reviewer:criterion"
	decide(req("evidence.personal.read", [reviewer_c12], "active", "1.3")).code == "no_grant"
	decide(req("evidence.personal.read", [owner], "active", null)).code == "no_grant"
	decide(req("evidence.personal.read", [admin], "active", null)).code == "no_grant"
	decide(req("evidence.personal.read", [reviewer_c12], "expired", "1.2")).allowed == true
}

# T-116-cont (الحزمة 1.21.0): حسم تعارض رقمين للمراجع في نطاقه، لا لمن قدّم رقماً ولا لفاعل النظام.
test_conflict_resolution_is_the_reviewers_and_never_a_submitters if {
	action := "evidence.conflict.resolve"
	decide(req(action, [reviewer_c12], "active", "1.2")).granted == "reviewer:criterion"
	decide(req(action, [reviewer_c12], "active", "1.3")).code == "no_grant"
	decide(req(action, [owner_c12], "active", "FW:1.2")).code == "no_grant"
	decide(req(action, [admin], "active", null)).code == "no_grant"
	decide(sys_req(action, "active")).allowed == false
	decide(req(action, [reviewer_c12], "expired", "1.2")).allowed == false
	decide(written_by(action, reviewer_c12, "1.2", "u1")).code == "separation_of_duties"
	decide(written_by(action, reviewer_c12, "1.2", "u2")).allowed == true
}

# T-101-cont3 (الحزمة 1.19.0، Q-298 البند 3): org.manage لمدير النظام ولمنحة إدارة بصلاحية الهيكل
# الصريحة أياً كان دورها؛ لا لمنحة إدارة بلاها، ولا لأي قيمة غير true، ولا خارج وحدة المنحة.
test_org_manage_is_admin_or_explicit_department_permission_only if {
	path := ["22222222-2222-2222-2222-222222222222", dept]
	outside := ["22222222-2222-2222-2222-222222222222"]
	every role in ["criterion_owner", "reviewer", "evidence_contributor"] {
		g := {"role": role, "scope": {"kind": "department", "id": dept}}
		decide(in_unit(req("org.manage", [g], "active", null), path)).code == "no_grant"
		every value in [false, null, "true", 1] {
			weak := object.union(g, {"manages_structure": value})
			decide(in_unit(req("org.manage", [weak], "active", null), path)).code == "no_grant"
		}
		explicit := object.union(g, {"manages_structure": true})
		decide(in_unit(req("org.manage", [explicit], "active", null), path)).granted == sprintf("%s:department", [role])
		decide(in_unit(req("org.manage", [explicit], "active", null), outside)).code == "no_grant"
		every action in ["org.import", "org.personal.read", "user.role.assign", "studio.approve"] {
			decide(in_unit(req(action, [explicit], "active", null), path)).code == "no_grant"
		}
	}
	every scope in [{"kind": "tenant", "id": ""}, {"kind": "criterion", "id": "1.2"}] {
		g := {"role": "criterion_owner", "scope": scope, "manages_structure": true}
		decide(in_unit(req("org.manage", [g], "active", "1.2"), path)).code == "no_grant"
	}
	decide(in_unit(req("org.manage", [admin], "active", null), path)).granted == "system_admin:tenant"
}

# محرك الفجوات (C5، T-108؛ الحزمة 1.13.0): القراءة بنطاق المعيار، والتشغيل بنطاق المستأجر وحده، وربط
# الممارسة لمالك المعيار في معياره؛ لا شيء منها لمدير النظام ولا لفاعل النظام.
test_gap_read_follows_the_criterion_and_run_needs_the_tenant if {
	decide(req("gap.read", [owner_c12], "active", "FW:1.2")).granted == "criterion_owner:criterion"
	decide(req("gap.read", [owner_c12], "active", "FW:1.3")).code == "no_grant"
	decide(req("gap.read", [owner_c12], "expired", "FW:1.2")).allowed == true
	decide(req("gap.run", [owner_c12], "active", null)).code == "no_grant"
	decide(req("gap.run", [owner], "active", null)).granted == "criterion_owner:tenant"
	decide(req("gap.run", [owner], "expired", null)).allowed == false
	decide(req("gap.run", [admin], "active", null)).code == "no_grant"
	decide(sys_req("gap.run", "active")).allowed == false
}

test_gap_link_is_the_owners_in_scope if {
	decide(req("gap.link", [owner_c12], "active", "FW:1.2")).allowed == true
	decide(req("gap.link", [owner_c12], "active", "FW:1.3")).code == "no_grant"
	decide(req("gap.link", [reviewer_c12], "active", "1.2")).code == "no_grant"
	decide(req("gap.link", [owner_c12], "expired", "FW:1.2")).allowed == false
}

# المعرفة المؤسسية (C2، T-103؛ الحزمة 1.14.0): القاموس يحرره مدير النظام ويعتمده المراجع، والدرس
# يسجله من يعمل على الملف ويعتمده المراجع، والملف القيادي لمدير النظام وحده؛ ولا شيء لفاعل النظام.
test_lexicon_is_drafted_by_the_admin_and_approved_by_the_reviewer if {
	decide(req("org.lexicon.manage", [admin], "active", null)).granted == "system_admin:tenant"
	decide(req("org.lexicon.approve", [admin], "active", null)).code == "no_grant"
	decide(req("org.lexicon.manage", [owner], "active", null)).code == "no_grant"
	decide(req("org.lexicon.manage", [admin], "expired", null)).allowed == false
	decide(sys_req("org.lexicon.approve", "active")).allowed == false
}

test_lesson_recording_follows_the_unit_and_never_approves if {
	decide(req("org.lesson.record", [owner], "active", null)).granted == "criterion_owner:tenant"
	decide(req("org.lesson.approve", [owner], "active", null)).code == "no_grant"
	decide(req("org.lesson.record", [owner_c12], "active", null)).code == "no_grant"
	decide(req("org.lesson.record", [admin], "active", null)).code == "no_grant"
	decide(in_unit(req("org.lesson.record", [reader_dept], "active", null), [dept])).granted == "criterion_owner:department"
	decide(req("org.lesson.record", [reader_dept], "active", null)).code == "no_grant"
}

test_persona_is_admin_only if {
	some action in ["org.persona.manage", "org.persona.approve"]
	decide(req(action, [admin], "active", null)).granted == "system_admin:tenant"
	decide(req(action, [owner], "active", null)).code == "no_grant"
	decide(sys_req(action, "active")).allowed == false
}

# ربط المستخدم بوظيفته (T-202-cont؛ الحزمة 1.33.0): لمدير النظام وحده، والمعتمد غير من سجل.
test_position_link_is_admin_only if {
	every action in ["org.position_link.manage", "org.position_link.approve"] {
		decide(req(action, [admin], "active", null)).granted == "system_admin:tenant"
		decide(req(action, [admin], "expired", null)).allowed == false
		decide(req(action, [owner], "active", null)).code == "no_grant"
		decide(sys_req(action, "active")).allowed == false
	}
}

test_position_link_is_approved_by_another if {
	decide(written_by("org.position_link.approve", admin, null, "u1")).code == "separation_of_duties"
	decide(written_by("org.position_link.approve", admin, null, "u2")).allowed == true
}

# الصياغة (C6، T-111؛ الحزمة 1.15.0): المالك يطلب ويقرأ ويعتمد، والمراجع يبت دون تعديل، وكلاهما بفصل المهام؛
# لا شيء منها لمدير النظام ولا لفاعل النظام.
written_by(action, grant, criterion, author) := json.patch(req(action, [grant], "active", criterion), [{"op": "replace", "path": "/context/submitted_by", "value": author}])

test_draft_decision_is_never_the_authors if {
	every pair in [["draft.approve", owner_c12, "FW:1.2"], ["draft.review", reviewer_c12, "1.2"]] {
		decide(written_by(pair[0], pair[1], pair[2], "u1")).code == "separation_of_duties"
		decide(written_by(pair[0], pair[1], pair[2], "u2")).allowed == true
	}
}

test_draft_actions_follow_adr_003 if {
	decide(req("draft.read", [owner_c12], "active", "FW:1.2")).allowed == true
	decide(req("draft.read", [owner_c12], "active", "FW:1.3")).code == "no_grant"
	decide(req("draft.request", [reviewer_c12], "active", "1.2")).code == "no_grant"
	decide(req("draft.request", [owner_c12], "expired", "FW:1.2")).allowed == false
	every action in ["draft.request", "draft.approve", "draft.review", "draft.read"] {
		decide(req(action, [admin], "active", null)).code == "no_grant"
		decide(sys_req(action, "active")).allowed == false
	}
}

# مصنع الوكلاء (C22، T-114؛ الحزمة 1.16.0): التصميم لمدير النظام ومالك المعيار بنطاق المستأجر، واعتماد
# الإدارة لمدير النظام وحده، واعتماد المشرف لكل دور؛ ولا شيء منها لفاعل النظام.
test_studio_design_and_approval_by_role if {
	decide(req("studio.design", [owner], "active", null)).granted == "criterion_owner:tenant"
	decide(req("studio.design", [owner_c12], "active", null)).code == "no_grant"
	decide(req("studio.approve", [admin], "active", null)).granted == "system_admin:tenant"
	decide(req("studio.approve", [owner], "active", null)).code == "no_grant"
	decide(req("studio.approve", [admin], "expired", null)).allowed == false
	decide(req("studio.read", [admin], "expired", null)).allowed == true
}

# الحزمة 1.38.0 (T-209-cont، Q-346): من طلب بناء دراسة أو أدخل أرقام أثرها لا يعتمده ولا يوافق عليه.
test_a_study_build_is_decided_by_another if {
	every action in ["studio.approve", "studio.supervise"] {
		decide(written_by(action, admin, null, "u1")).code == "separation_of_duties"
		decide(written_by(action, admin, null, "u2")).allowed == true
	}
}

test_studio_is_never_the_system_actors if {
	every action in ["studio.read", "studio.design", "studio.approve", "studio.supervise"] {
		decide(sys_req(action, "active")).allowed == false
	}
}

test_studio_supervise_follows_the_unit if {
	decide(in_unit(req("studio.supervise", [reader_dept], "active", null), [dept])).allowed == true
	decide(req("studio.supervise", [reader_dept], "active", null)).code == "no_grant"
}

# الاستشاري (C23، T-115؛ الحزمة 1.17.0): الرادار يرفع بفاعل النظام وحده ولا يبت، والبت والتشغيل لمالك
# المعيار والمراجع بنطاقهما، ولا شيء لمدير النظام.
contributor := {"role": "evidence_contributor", "scope": {"kind": "tenant", "id": ""}}

test_advisor_actions_by_role_and_scope if {
	decide(req("advisor.proposal.read", [contributor], "active", null)).allowed == true
	decide(req("advisor.proposal.decide", [contributor], "active", null)).code == "no_grant"
	decide(req("advisor.proposal.decide", [owner], "active", null)).granted == "criterion_owner:tenant"
	decide(req("advisor.proposal.decide", [owner_c12], "active", null)).code == "no_grant"
	decide(req("advisor.run", [owner], "active", null)).allowed == true
	decide(req("advisor.run", [owner], "expired", null)).allowed == false
	decide(req("advisor.proposal.read", [owner], "expired", null)).allowed == true
	every action in ["advisor.proposal.read", "advisor.proposal.decide", "advisor.run"] {
		decide(req(action, [admin], "active", null)).code == "no_grant"
	}
}

test_the_system_actor_raises_proposals_and_never_decides_them if {
	decide(sys_req("advisor.proposal.raise", "active")).allowed == true
	decide(req("advisor.proposal.raise", [owner, admin], "active", null)).allowed == false
	every action in ["advisor.proposal.read", "advisor.proposal.decide", "advisor.run", "evidence.read"] {
		decide(sys_req(action, "active")).allowed == false
	}
}

# حالة تطبيق بند أيزو (C3، T-105-cont2؛ الحزمة 1.20.0): لمالك المعيار بنطاقه، ولا يملكها فاعل النظام.
test_clause_assess_is_the_owners_in_scope if {
	decide(req("framework.clause_assess", [owner_c12], "active", "FW:1.2")).allowed == true
	decide(req("framework.clause_assess", [owner_c12], "active", "FW:1.3")).code == "no_grant"
	decide(req("framework.clause_assess", [reviewer_c12], "active", "1.2")).code == "no_grant"
	decide(req("framework.clause_assess", [admin], "active", null)).code == "no_grant"
	decide(req("framework.clause_assess", [owner_c12], "expired", "FW:1.2")).allowed == false
	decide(sys_req("framework.clause_assess", "active")).allowed == false
}

# مراجعة المراجع (C3، T-119؛ الحزمة 1.22.0): لمدير النظام وحده، ولا يملكها فاعل النظام.
test_reference_reviews_are_the_admins_and_never_the_systems if {
	every action in ["framework.reference_verify", "framework.reference_approve"] {
		decide(req(action, [admin], "active", null)).allowed == true
		decide(req(action, [admin], "expired", null)).allowed == false
		decide(req(action, [owner, reviewer_c12], "active", null)).code == "no_grant"
		decide(sys_req(action, "active")).allowed == false
	}
}

# التصدير (C8، T-113؛ الحزمة 1.24.0): لمالك المعيار والمراجع بنطاقهما، ويبقى بعد انتهاء الرخصة.
test_export_follows_the_criterion_scope_and_survives_expiry if {
	decide(req("export.create", [owner_c12], "active", "FW:1.2")).allowed == true
	decide(req("export.create", [owner_c12], "expired", "FW:1.2")).allowed == true
	decide(req("export.create", [owner_c12], "invalid", "FW:1.2")).allowed == false
	decide(req("export.create", [owner_c12], "active", "FW:1.3")).code == "no_grant"
	decide(req("export.create", [reviewer_c12], "active", "1.2")).allowed == true
	decide(req("export.create", [admin], "active", null)).code == "no_grant"
	decide(sys_req("export.create", "active")).allowed == false
}

# مكتبة المراجع (C3، T-120؛ الحزمة 1.25.0): البحث البشري بنطاق المستأجر، وبحث الوكيل لفاعل النظام وحده.
test_library_search_is_tenant_wide_and_agent_search_is_the_systems if {
	decide(req("library.search", [admin], "active", null)).allowed == true
	decide(req("library.search", [admin], "expired", null)).allowed == true
	decide(req("library.search", [admin], "invalid", null)).allowed == false
	decide(req("library.search", [owner_c12], "active", null)).code == "no_grant"
	decide(sys_req("library.search", "active")).allowed == false
	decide(sys_req("library.agent_search", "active")).allowed == true
	decide(sys_req("library.agent_search", "expired")).allowed == false
	decide(req("library.agent_search", [admin], "active", null)).allowed == false
}

# أسماء الأطر المنشورة (C3، T-117؛ الحزمة 1.27.0): لكل دور بأي نطاق، ولا توسّع framework.read.
test_published_framework_names_are_read_at_any_scope if {
	unit := {"role": "evidence_contributor", "scope": {"kind": "department", "id": "u9"}}
	decide(req("framework.published.read", [owner_c12], "active", null)).granted == "criterion_owner:criterion"
	decide(req("framework.published.read", [unit], "active", null)).granted == "evidence_contributor:department"
	decide(req("framework.published.read", [unit], "expired", null)).allowed == true
	decide(req("framework.published.read", [unit], "invalid", null)).allowed == false
	decide(req("framework.read", [unit, owner_c12], "active", null)).code == "no_grant"
	decide(req("framework.published.read", [], "active", null)).code == "no_grant"
	decide(sys_req("framework.published.read", "active")).allowed == false
	other := json.patch(req("framework.published.read", [unit], "active", null), [{"op": "replace", "path": "/resource/tenant_id", "value": "t2"}])
	decide(other).code == "cross_tenant"
}

# خط الأساس لتصفير البيروقراطية (C25، T-201؛ الحزمة 1.28.0): بوحدة الإجراء، والتجميد لمراجع لم يحرر المسودة.
zb_grant(role) := {"role": role, "scope": {"kind": "department", "id": "u1"}}

zb_at(action, role, path) := json.patch(req(action, [zb_grant(role)], "active", null), [{"op": "add", "path": "/resource/unit_path", "value": path}])

test_baseline_follows_the_unit_and_the_freezer_is_not_an_editor if {
	every role in ["criterion_owner", "evidence_contributor", "system_admin"] {
		decide(zb_at("zb.procedure.manage", role, ["u1", "s1"])).allowed == true
		decide(zb_at("zb.procedure.manage", role, ["u2", "s1"])).code == "no_grant"
		decide(zb_at("zb.baseline.freeze", role, ["u1", "s1"])).code == "no_grant"
	}
	decide(zb_at("zb.procedure.manage", "reviewer", ["u1", "s1"])).code == "no_grant"
	frozen := zb_at("zb.baseline.freeze", "reviewer", ["u1", "s1"])
	decide(frozen).allowed == true
	own := json.patch(frozen, [{"op": "add", "path": "/context/submitted_by", "value": frozen.subject.user_id}])
	decide(own).code == "separation_of_duties"
	decide(req("zb.procedure.read", [admin], "expired", null)).allowed == true
	decide(req("zb.procedure.manage", [admin], "expired", null)).allowed == false
	every action in ["zb.procedure.read", "zb.procedure.manage", "zb.baseline.freeze"] {
		decide(sys_req(action, "active")).allowed == false
	}
}

# الفرز وقواعده (C25، T-202؛ الحزمة 1.30.0): القرار لمراجع غير من فرز، والقواعد لمراجع غير من حررها.
test_triage_is_decided_by_another_person if {
	every role in ["criterion_owner", "evidence_contributor", "system_admin"] {
		decide(zb_at("zb.triage.run", role, ["u1", "s1"])).allowed == true
		decide(zb_at("zb.triage.run", role, ["u2", "s1"])).code == "no_grant"
		decide(zb_at("zb.decision.approve", role, ["u1", "s1"])).code == "no_grant"
	}
	decide(zb_at("zb.triage.run", "reviewer", ["u1", "s1"])).code == "no_grant"
	decide(zb_at("zb.ruleset.manage", "evidence_contributor", ["u1", "s1"])).code == "no_grant"
	decide(req("zb.ruleset.manage", [admin], "active", null)).allowed == true
	every action in ["zb.decision.approve", "zb.ruleset.approve"] {
		taken := zb_at(action, "reviewer", ["u1", "s1"])
		decide(taken).allowed == true
		own := json.patch(taken, [{"op": "add", "path": "/context/submitted_by", "value": taken.subject.user_id}])
		decide(own).code == "separation_of_duties"
	}
	decide(req("zb.triage.run", [admin], "expired", null)).allowed == false
	every action in ["zb.triage.run", "zb.decision.approve", "zb.ruleset.manage", "zb.ruleset.approve"] {
		decide(sys_req(action, "active")).allowed == false
	}
}

# دفتر القياس والعائد (C31، T-205؛ الحزمة 1.31.0): الاعتماد لمراجع غير من سجل، ومدير النظام خارجه.
test_the_ledger_is_approved_by_another_person if {
	every role in ["criterion_owner", "evidence_contributor"] {
		decide(zb_at("roi.entry.manage", role, ["u1", "s1"])).allowed == true
		decide(zb_at("roi.entry.manage", role, ["u2", "s1"])).code == "no_grant"
		decide(zb_at("roi.entry.approve", role, ["u1", "s1"])).code == "no_grant"
	}
	decide(zb_at("roi.entry.manage", "reviewer", ["u1", "s1"])).code == "no_grant"
	decide(zb_at("roi.reference.manage", "evidence_contributor", ["u1", "s1"])).code == "no_grant"
	every action in ["roi.entry.approve", "roi.reference.approve"] {
		taken := zb_at(action, "reviewer", ["u1", "s1"])
		decide(taken).allowed == true
		own := json.patch(taken, [{"op": "add", "path": "/context/submitted_by", "value": taken.subject.user_id}])
		decide(own).code == "separation_of_duties"
	}
	every action in ["roi.read", "roi.entry.manage", "roi.entry.approve", "roi.reference.manage", "roi.reference.approve"] {
		decide(req(action, [admin], "active", null)).allowed == false
		decide(sys_req(action, "active")).allowed == false
	}
}

# المشروع والمهمة (السياق 27، T-420؛ الحزمة 1.42.0؛ والتشغيل T-421، 1.44.0): الدور والعضوية معاً، ومنحة الجهة كلها لا تكفي.
project_at(action, role, place) := json.patch(
	req(action, [{"role": role, "scope": {"kind": "tenant", "id": null}}], "active", null),
	[{"op": "add", "path": "/resource/project_role", "value": place}],
)

test_a_project_opens_to_its_members_only if {
	every action in ["project.create", "project.read", "project.manage", "task.read", "task.create", "task.manage", "run.read", "run.start", "run.stop", "run.resume", "run.answer"] {
		decide(project_at(action, "criterion_owner", "owner")).allowed == true
		decide(project_at(action, "criterion_owner", null)).code == "no_grant"
		decide(project_at(action, "criterion_owner", "stranger")).code == "no_grant"
		decide(json.remove(project_at(action, "criterion_owner", "owner"), ["/resource/project_role"])).code == "no_grant"
		decide(project_at(action, "system_admin", "owner")).code == "no_grant"
		decide(sys_req(action, "active")).allowed == false
	}
	decide(project_at("task.manage", "evidence_contributor", "task_owner")).allowed == true
	decide(project_at("task.manage", "evidence_contributor", "member")).code == "no_grant"
	decide(project_at("project.create", "evidence_contributor", "owner")).code == "no_grant"
	decide(project_at("task.read", "reviewer", "member")).allowed == true
	decide(project_at("task.create", "reviewer", "member")).code == "no_grant"
	decide(project_at("run.read", "reviewer", "member")).allowed == true
	decide(project_at("run.start", "reviewer", "owner")).code == "no_grant"
	decide(project_at("run.start", "evidence_contributor", "task_owner")).code == "no_grant"
	decide(project_at("run.start", "criterion_owner", "task_owner")).allowed == true
	decide(project_at("run.start", "criterion_owner", "member")).code == "no_grant"
}

test_a_run_starts_under_a_working_licence_only if {
	owner := {"role": "criterion_owner", "scope": {"kind": "tenant", "id": null}}
	place := [{"op": "add", "path": "/resource/project_role", "value": "owner"}]
	decide(json.patch(req("run.start", [owner], "expired", null), place)).allowed == false
	decide(json.patch(req("run.read", [owner], "expired", null), place)).allowed == true
}

stands(role) := [{"op": "add", "path": "/resource/project_role", "value": role}]

# T-437 (الحزمة 1.46.0): الإيقاف لا تحجبه حالة رخصة، ولا يملكه عضو لم يبدأ التشغيل.
test_a_run_stops_under_any_licence if {
	owner := {"role": "criterion_owner", "scope": {"kind": "tenant", "id": null}}
	every state in ["active", "expired", "clock_rollback", "invalid", null] {
		decide(json.patch(req("run.stop", [owner], state, null), stands("starter"))).allowed == true
		decide(json.patch(req("run.stop", [owner], state, null), stands("member"))).code == "no_grant"
	}
	decide(json.patch(req("run.resume", [owner], "expired", null), stands("starter"))).allowed == false
	decide(project_at("run.stop", "reviewer", "owner")).allowed == true
	decide(project_at("run.resume", "reviewer", "owner")).code == "no_grant"
	decide(project_at("run.answer", "evidence_contributor", "asked")).allowed == true
	decide(project_at("run.answer", "evidence_contributor", "member")).code == "no_grant"
	decide(project_at("run.stop", "criterion_owner", "asked")).code == "no_grant"
}
