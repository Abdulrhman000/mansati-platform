"""نقطة القرار ``authorize(subject, action, resource, context)`` (S10، C21؛ T-006a).

**القرار في OPA/Rego (T-018a؛ C21، DS-11.R010)** خلف التوقيع نفسه: هذا الملف يحمل الجداول (مصدرها
الوحيد؛ ``app/policy/bundle.py`` يولّد منها ``data.json`` للحزمة)، ويبني مدخل OPA، ويترجم رمز
القرار إلى ``Decision`` بالأسباب العربية. المنطق في ``app/policy/rego/mansati/*.rego``.
**فشل مغلق:** OPA غير متاح، أو مهلة، أو خطأ، أو نتيجة غير معرّفة، أو حزمة أو إصدار غير صالح ←
رفض بسبب داخلي مميز (``FAILURE_REASONS``) وسجل خطأ (``app/policy/opa.py``).

القواعد (ADR-003 §4):
- الرفض افتراضي: إجراء غير معروف، أو لا منحة تغطيه ← رفض.
- لا عبور بين مستأجرين: ``resource.tenant_id`` يساوي ``subject.tenant_id``
  (طبقة فوق عزل RLS في القاعدة).
- الصلاحية = الدور × النطاق: منحة بنطاق المستأجر تغطي كل موارده،
  ومنحة بنطاق معيار تغطي موارد ذلك المعيار فقط، ومنحة بنطاق إدارة (وحدة تنظيمية) تغطي موارد الوحدة
  وما تحتها فقط (Q-180، Q-240؛ DS-02.R001 البندان 1 و 4): المستدعي يمرر ``Resource.unit_path``
  (وحدة المورد ثم آباؤها حتى القطاع) من الرسم المحفوظ وقت الطلب، فتغيّر الهيكل يسري على القرار فوراً.
- فصل المهام: من رفع الدليل لا يعتمده ولا يرفضه، ومن طلب المسودة أو حررها لا يبت فيها
  (``context["submitted_by"]``).
- **حالة الرخصة (C11، Q-59، Q-80، Q-71؛ T-014-cont):** لكل إجراء فئة عملية (``ACTION_OPERATIONS``)،
  ويُقبل فقط إن سمحت بها حالة رخصة مستأجر الفاعل (``ENFORCEMENT``): في ``expired`` و
  ``clock_rollback`` القراءة والتدقيق والتصدير وتجديد الرخصة (ومهام الاحتفاظ) وحدها، وفي ``invalid``
  تجديد الرخصة وحده. حالة غير معروفة (``Subject.license_state = None``) ← رفض (فشل مغلق).
  ``LICENCE_EXEMPT`` (إيقاف الوكيل، والتشغيل) لا تحجبه أي حالة، معروفة (Q-165) أو مجهولة (Q-209).
  الحالة يملؤها ``identity.web.licensed_subject`` لكل طلب، والبوابة والعامل لفاعلهما النظامي.
- **سجل القرارات (C21؛ T-018f):** كل قرار، وكل تعذّر، يُلحق بسجل القرارات في الذاكرة (لا اتصال
  قاعدة هنا؛ ``app/policy/decision_log.py``). قرار لا يتسع له السجل رفض ``policy_log_full``.
- **فاعل النظام** (``Subject.for_system``): مكوّن لا مستخدم (البوابة، والعامل)، بلا منح؛ يملك
  ``SYSTEM_ACTIONS`` وحدها، ولا يملكها مستخدم، ومعها ``SYSTEM_SAFETY_ACTIONS`` (إيقاف الوكيل) التي
  يملكها مدير النظام أيضاً (Q-210).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from app.commercial.api import LicenseState, Operation
from app.policy import decision_log
from app.policy.opa import FAILURE_CODES, OpaEngine, OpaSettings, PolicyEngine, PolicyFailure

SYSTEM_USER_ID = UUID(int=0)


class Role(StrEnum):
    SYSTEM_ADMIN = "system_admin"
    CRITERION_OWNER = "criterion_owner"
    EVIDENCE_CONTRIBUTOR = "evidence_contributor"
    REVIEWER = "reviewer"


class ScopeKind(StrEnum):
    TENANT = "tenant"
    CRITERION = "criterion"
    DEPARTMENT = "department"
    """وحدة تنظيمية وما تحتها (C2)؛ المعرّف معرّف الوحدة (UUID بصيغته القياسية)."""


@dataclass(frozen=True)
class Scope:
    kind: ScopeKind
    id: str = ""

    def __post_init__(self) -> None:
        if (self.kind is ScopeKind.TENANT) != (self.id == ""):
            raise ValueError("نطاق المستأجر بلا معرّف، ونطاق المعيار والإدارة بمعرّف إلزاماً")
        if self.kind is ScopeKind.DEPARTMENT and not _canonical_uuid(self.id):
            raise ValueError("معرّف نطاق الإدارة معرّف وحدة (UUID بصيغته القياسية)")


def _canonical_uuid(value: str) -> bool:
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


TENANT_SCOPE = Scope(ScopeKind.TENANT)


@dataclass(frozen=True)
class Grant:
    role: Role
    scope: Scope = TENANT_SCOPE
    manages_structure: bool = False
    """صلاحية تعديل الهيكل (``DEPARTMENT_ACTIONS``) التي يضيفها مدير النظام صراحة إلى منحة إدارة
    (Q-298 البند 3)؛ لا تأتي مع المنحة نفسها."""

    def __post_init__(self) -> None:
        if self.manages_structure and self.scope.kind is not ScopeKind.DEPARTMENT:
            raise ValueError("صلاحية تعديل الهيكل تُضاف إلى منحة على إدارة محددة فقط")


@dataclass(frozen=True)
class Subject:
    user_id: UUID
    tenant_id: UUID
    grants: frozenset[Grant] = field(default_factory=frozenset)
    license_state: LicenseState | None = None
    """حالة رخصة المستأجر وقت الطلب (سمة بيئة، C11)؛ ``None`` = غير معروفة ← رفض كل إجراء."""
    system: bool = False

    @classmethod
    def for_system(cls, tenant_id: UUID, license_state: LicenseState | None) -> Subject:
        return cls(SYSTEM_USER_ID, tenant_id, frozenset(), license_state, system=True)


@dataclass(frozen=True)
class Resource:
    type: str
    tenant_id: UUID
    id: str | None = None
    criterion_id: str | None = None
    """المعيار الذي ينتمي إليه المورد، إن وُجد؛ به تُطابق منح نطاق المعيار."""
    unit_path: tuple[str, ...] | None = None
    """وحدة المورد ثم آباؤها حتى القطاع (معرّفات)، إن كان للمورد وحدة؛ بها تُطابق منح نطاق الإدارة.
    ``None``: مورد على مستوى المستأجر، لا تغطيه منحة إدارة."""
    project_role: str | None = None
    """دور الفاعل في مشروع المورد (T-420)، يقرؤه المستدعي من عضويته وقت الطلب. ``None``: ليس عضواً،
    فلا يملك أي إجراء في ``PROJECT_ROLES`` مهما كانت منحته."""


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    license_state: str | None = None
    """حالة الرخصة إن كان الرفض بسببها (``unknown`` إن لم تُعرف)؛ ``None`` لغير ذلك."""


# مصفوفة الدور × الإجراء (ADR-003 §4). الإجراءات غير المذكورة هنا غير معروفة فتُرفض.
# سجل التدقيق (C10، T-020): ``audit.read`` يعرض الأحداث بحقولها الشخصية محجوبة، و
# ``audit.personal.read`` يكشفها؛ ``audit.export`` يصدّرها كاملة (السلسلة لا تُتحقق إلا كاملة).
# المراجع يقرأ السجل محجوباً بمنحة نطاق المستأجر فقط (المورد بلا معيار) [افتراض، سؤال في وصف PR].
# الرسم المؤسسي (C2، T-101؛ DS-02.R008): "رسم يقرؤه كل وكيل"، فـ ``org.read`` لكل الأدوار بمنحة نطاق
# المستأجر (المورد بلا معيار)، و ``org.import`` لمدير النظام وحده [افتراض، سؤال في وصف PR].
# T-101-cont: ``org.personal.read`` يكشف أسماء الأشخاص في الرسم (Q-235، كـ ``audit.personal.read``)
# لمدير النظام وحده. و ``org.manage`` لواجهات الكتابة (Q-248) لمدير النظام، ولمنحة نطاق الإدارة
# على وحدتها وما تحتها إن أضاف إليها مدير النظام صلاحية الهيكل صراحة (``DEPARTMENT_ACTIONS``)، لا
# لأي دور بدوره ولا لمنحة إدارة بلا الإضافة (Q-254، Q-298 البند 3؛ T-101-cont3).
# محرك الأطر (C3، T-104؛ DS-03.R027): ``framework.read`` لكل الأدوار (منحة المعيار تقرأ بند معيارها،
# فالمورد يحمل رمز المعيار)، و ``framework.manage`` (الإنشاء والتحرير والاستيراد ومراجعة المقترح)،
# و ``framework.extract`` (مقترح من وثيقة عبر بوابة النماذج)، و ``framework.publish`` (النشر بإنسان،
# وليس لفاعل النظام) لمدير النظام وحده [افتراض، سؤال في وصف PR].
# T-105-cont2: ``framework.clause_assess`` (حالة تطبيق بند أيزو) لمالك المعيار بنطاقه، كـ
# ``gap.link``: حكم إنسان، فلا فاعل نظام يملكه ولا مدير النظام [افتراض، سؤال في وصف PR].
# سجل الأدلة (C4، T-106؛ DS-06.R007، DS-07.R011): الرفع والإرسال ``evidence.submit``، والبت
# ``evidence.approve`` و ``evidence.reject`` بفصل المهام، والقراءة ``evidence.read`` كما في ADR-003.
# جديد: ``evidence.lock`` (قفل فترة قبل الصياغة، X-11) و ``evidence.replace`` (فتح بديل لدليل فترة
# مقفلة بحدث مُدقَّق) لمالك المعيار، و ``evidence.personal.read`` (كشف الحقول الشخصية في بيانات الإيميل
# والمستند، كـ ``audit.personal.read``) للمراجع الذي يبت فيها؛ وكلها بنطاق المعيار أو الإدارة
# [افتراض، سؤال في وصف PR]. مدير النظام لا يملك شيئاً منها.
# T-106-cont: ``evidence.unlock`` (فك القفل بسبب إلزامي، Q-277) لمالك المعيار بنطاقه كالقفل.
# محرك الفجوات (C5، T-108؛ DS-06.R007): ``gap.read`` لمن يقرأ الأدلة وبنطاقه، و ``gap.run`` (تشغيل
# على الإطار كله، فالمورد بلا معيار ويلزمه نطاق المستأجر) لمالك المعيار والمراجع، و ``gap.link``
# (ربط إجراء أو اختصاص ببند) لمالك المعيار في معياره [افتراض، سؤال في وصف PR].
# المعرفة المؤسسية (C2، T-103؛ DS-02.R007، DS-05.R005): القراءة ``org.read``. القاموس يقترحه مدير
# النظام (``org.lexicon.manage``) ويعتمده المراجع (``org.lexicon.approve``)؛ والدرس يسجله من يعمل
# على الملف (``org.lesson.record``) ويعتمده المراجع (``org.lesson.approve``)؛ والملف القيادي بيانات
# شخصية فتحريره واعتماده (``org.persona.manage`` و ``org.persona.approve``) لمن يملك
# ``org.personal.read`` وحده. والمعتمد غير المحرر في الثلاثة، يفرضه السياق والقاعدة [افتراض].
# T-202-cont: ربط المستخدم بوظيفته بيانات شخصية كذلك، فتسجيله (``org.position_link.manage``)
# واعتماده (``org.position_link.approve``) لمدير النظام وحده بفصل المهام: مديران [افتراض].
# الصياغة (C6، T-111؛ ADR-003 §4): مالك المعيار يطلب المسودة ويحررها (``draft.request``) ويقرؤها
# ويعتمدها (``draft.approve``)، والمراجع يقرأ ويبت دون تعديل (``draft.review``)؛ وكلاهما بفصل
# المهام.
# مصنع الوكلاء (C22، T-114؛ DS-03.R028): ``studio.design`` (بناء الفرقة واختبارها وتقديمها) لمدير
# النظام ومالك المعيار، و ``studio.approve`` (اعتماد الإدارة) لمدير النظام وحده، و
# ``studio.supervise`` (اعتماد المشرف) لكل دور، والخدمة تقصره على مشرف العضو نفسه وبنطاق وحدته.
# النشر بلا إجراء جديد: ``agent.register`` و ``agent.manage`` في السجل. لا شيء منها لفاعل النظام
# [افتراض، سؤال في وصف PR].
# الاستشاري (C23، T-115؛ DS-03.R018): ``advisor.proposal.read`` لمن يقرأ الفجوات وبنطاقه، و
# ``advisor.run`` (تشغيل مهارة استشارية بعدستها) و ``advisor.proposal.decide`` (قبول المقترح أو رفضه
# أو تأجيله) لمالك المعيار والمراجع. ``advisor.proposal.raise`` لفاعل النظام وحده: الرادار يرفع
# مقترحاً ولا يبت فيه، ولا يقرأ دليلاً (Q-291 البند 8). مدير النظام لا يملك شيئاً منها (Q-296
# البند 12) [افتراض، سؤال في وصف PR].
# T-116-cont: ``evidence.conflict.resolve`` (حسم تعارض رقمين معتمدين) للمراجع الذي يعتمد الأدلة، على
# نطاق كل المصادر المتعارضة، وبفصل المهام عن كل من قدّم رقماً؛ وليس لفاعل النظام ولا لمدير النظام
# [افتراض، سؤال في وصف PR].
# T-119: ``framework.reference_verify`` (تسجيل نتيجة مراجعة مرجع على موقع ناشره) و
# ``framework.reference_approve`` (اعتماد طبعة جديدة، بيد غير من سجلها كما في النشر) لمدير النظام
# وحده، وليسا لفاعل النظام [افتراض، سؤال في وصف PR]. القراءة ``framework.read``.
# T-113: ``export.create`` (ملف DOCX أو XLSX) لمن يقرأ المسودات: مالك المعيار والمراجع بنطاق
# المعيار، ومعه صلاحية قراءة كل ما في الملف. فئته EXPORT فيبقى متاحاً بعد انتهاء الرخصة
# (ADR-001). ليس لمدير النظام ولا لفاعل النظام [افتراض، سؤال في وصف PR].
# T-120: ``library.search`` (مقاطع من مكتبة المراجع بمنح السجل، CR-005) لمن يعمل على الأطر: مدير
# النظام ومالك المعيار والمراجع، بنطاق المستأجر كقراءة سجل المراجع. و ``library.agent_search`` لفاعل
# النظام وحده: وكيل يبحث بمنح خطته؛ فئته TASK_START فيتوقف بانتهاء الرخصة [افتراض، سؤال في وصف PR].
# T-117: ``framework.published.read`` (أسماء الأطر المنشورة وأرقام نسخها المنشورة وحدها) لمن يملك
# ``framework.read``، وبأي نطاق (``ANY_SCOPE_ACTIONS``): صاحب المعيار أو الإدارة يختار إطاره من
# القائمة، ولا يقرأ به بنداً ولا مسودة إطار (Q-318).
# خط الأساس لتصفير البيروقراطية (C25، T-201؛ DS-04.R003): ``zb.procedure.read`` لكل الأدوار، و
# ``zb.procedure.manage`` (حصر الإجراء وأرقامه، نموذجاً أو ملفاً) لمدير النظام ومالك المعيار
# والمساهم، و ``zb.baseline.freeze`` (التجميد، وهو اعتماد) للمراجع بفصل المهام عن كل من حرر المسودة.
# كلها بنطاق المستأجر أو وحدة الإجراء، ولا معيار للمورد. وليس منها شيء لفاعل النظام
# [افتراض، سؤال في وصف PR].
# الفرز (T-202؛ C25 الخطوتان 2 و 3): ``zb.triage.run`` لمن يحصر، و ``zb.decision.approve`` للمراجع
# غير من فرز. وقواعد الفرز للمستأجر كله: ``zb.ruleset.manage`` لمدير النظام ومالك المعيار، و
# ``zb.ruleset.approve`` للمراجع غير من حررها. والقراءة كلها بـ ``zb.procedure.read``.
# دفتر القياس والعائد (C31، T-205؛ DS-07.R006 إلى DS-07.R008): ``roi.read`` لمن يقرأ الأدلة، و
# ``roi.entry.manage`` (ربط أرقام خط الأساس بأدلتها، وتسجيل القيود) لمالك المعيار والمساهم، و
# ``roi.reference.manage`` (تكلفة الساعة والوسيط الإقليمي، للمستأجر كله) لمالك المعيار. والاعتماد
# كله للمراجع غير من سجل: ``roi.entry.approve`` و ``roi.reference.approve``. مدير النظام لا يقرأ
# الأدلة فلا يملك منها شيئاً، ولا فاعل النظام [افتراض، سؤال في وصف PR].
# بوابة النضج (C24، T-208؛ DS-09.R013): ``agent.performance.read`` (بطاقة كل وكيل) لمدير النظام
# والمراجع، ومشرف الوكيل يقرأ بطاقته ويوافق ويقرر اقتراحاته بـ ``agent.supervise`` التي تقصرها
# الخدمة عليه. ``agent.score`` لهما ولمالك المعيار، و ``agent.promotion.request`` للمدير والمالك، و
# ``agent.promotion.approve`` (الإدارة) للمدير. و ``maturity.delegation.record`` لمالك المعيار، فهو
# يقرأ دليله والمدير لا يقرؤه. و ``maturity.delegation.withdraw`` لهما: السحب يقلّص الصلاحية ولا
# يلزمه الدليل (T-208-cont) [افتراض]. السياسة يحررها المدير ويعتمدها المراجع.
# والشروط مجتمعة في ``promotion.rego``. لا شيء منها لفاعل النظام [افتراض].
# مصفوفة السجل للجهة (C26، T-206؛ DS-05.R006): ``register.matrix.manage`` لمدير النظام، و
# ``register.matrix.approve`` للمراجع غير من حررها، والقراءة لهما ولمالك المعيار الذي يطلب المسودات.
# كلها بنطاق المستأجر، ولا شيء منها لفاعل النظام [افتراض].
# البحث والتطوير (C24، T-209؛ DS-09.R007، DS-09.R010): عتبات الإشارات يحررها مدير النظام
# (``rnd.policy.manage``) ويعتمدها المراجع غير من حررها (``rnd.policy.approve``)، ويقرؤها من يقرأ
# أداء الوكلاء. و ``rnd.scan.run`` و ``rnd.study.read`` لمالك المعيار والمراجع، و
# ``rnd.study.assess`` (أرقام الأثر الصافي بأدلتها) لمالك المعيار، فالمدير لا يقرأ الأدلة. لا شيء
# منها لفاعل النظام [افتراض].
# تصدير SIEM (C10، T-210؛ CR-003): الوجهة تستقبل السجل كاملاً بحقوله الشخصية، فيحررها مدير النظام
# (``audit.siem.manage``) ويعتمدها المراجع غير من حررها (``audit.siem.approve``)، والحال لهما
# (``audit.siem.read``). و ``audit.siem.stop`` للمدير وحده بلا معتمد: يقلّص ما يخرج، وفئته تدقيق
# فيبقى بعد انتهاء الرخصة ما دام التصدير باقياً [افتراض، سؤال في وصف PR].
# الاحتفاظ (C12، T-213-cont): مدير النظام يحرر المدد ويطلب المعاينة (``audit.retention.manage``)،
# والمراجع يعتمد المدد والحذف ورفع الحجز (``audit.retention.approve``)، لا ما حرره أو طلبه أو وضعه.
# و ``audit.retention.hold`` لهما: الحجز يمنع الحذف، وفئته تدقيق فيبقى بعد انتهاء الرخصة [افتراض].
# خروج الجهة (C12، T-213-cont): مدير النظام يطلب التصدير أو الحذف، والمراجع يعتمد ما لم يطلبه
# [افتراض]. الفئة تصدير فتبقى بعد انتهاء الرخصة: الجهة تأخذ بياناتها حين ينتهي اشتراكها.
# مصادر الملفات (C19، T-410): ``source.manage`` لمدير النظام وحده: يضيف مجلداً من قائمة المشغّل بإقرار
# G5، ويطلب جرده. و ``source.read`` للدور نفسه لأن الجرد يكشف أسماء الملفات [افتراض]، وفئتها
# قراءة كي لا يحجبها انتهاء الرخصة (Q-59).
PERMISSIONS: Mapping[Role, frozenset[str]] = {
    Role.SYSTEM_ADMIN: frozenset(
        {
            "user.read",
            "user.create",
            "user.role.assign",
            "user.role.revoke",
            "user.mfa.reset",
            "user.invitation.issue",
            "user.update",
            "settings.read",
            "settings.manage",
            "sso.provider.read",
            "sso.provider.manage",
            "license.manage",
            "capability.read",
            "capability.manage",
            "agent.read",
            "agent.register",
            "agent.manage",
            "agent.suspend",
            "agent.supervisor.assign",
            "agent.performance.read",
            "agent.score",
            "agent.supervise",
            "agent.promotion.request",
            "agent.promotion.approve",
            "maturity.delegation.withdraw",
            "maturity.policy.manage",
            "rnd.policy.manage",
            "register.matrix.read",
            "register.matrix.manage",
            "event.stream.read",
            "event.stream.manage",
            "audit.read",
            "audit.personal.read",
            "audit.verify",
            "audit.export",
            "audit.siem.read",
            "audit.siem.manage",
            "audit.siem.stop",
            "audit.retention.read",
            "audit.retention.manage",
            "audit.retention.hold",
            "audit.tenant_exit.read",
            "audit.tenant_exit.request",
            "org.read",
            "org.import",
            "org.manage",
            "org.personal.read",
            "org.lexicon.manage",
            "org.persona.manage",
            "org.persona.approve",
            "org.position_link.manage",
            "org.position_link.approve",
            "framework.read",
            "framework.published.read",
            "framework.manage",
            "framework.extract",
            "framework.publish",
            "framework.reference_verify",
            "framework.reference_approve",
            "library.search",
            "studio.read",
            "studio.design",
            "studio.approve",
            "studio.supervise",
            "zb.procedure.read",
            "zb.procedure.manage",
            "zb.triage.run",
            "zb.ruleset.manage",
            "source.manage",
            "source.read",
        }
    ),
    Role.CRITERION_OWNER: frozenset(
        {"criterion.read", "evidence.read", "evidence.link", "draft.request", "draft.approve"}
        | {"draft.read"}
        | {"project.create", "project.read", "project.manage"}
        | {"task.read", "task.create", "task.manage", "run.read", "run.start"}
        | {"run.stop", "run.resume", "run.answer"}
        | {"org.read", "framework.read", "evidence.lock", "evidence.replace", "evidence.unlock"}
        | {"gap.read", "gap.run", "gap.link", "org.lesson.record"}
        | {"studio.read", "studio.design", "studio.supervise", "framework.clause_assess"}
        | {"advisor.proposal.read", "advisor.proposal.decide", "advisor.run", "export.create"}
        | {"library.search", "framework.published.read"}
        | {"zb.procedure.read", "zb.procedure.manage", "zb.triage.run", "zb.ruleset.manage"}
        | {"roi.read", "roi.entry.manage", "roi.reference.manage"}
        | {"agent.supervise", "agent.score", "agent.promotion.request"}
        | {"maturity.delegation.record", "maturity.delegation.withdraw", "register.matrix.read"}
        | {"rnd.scan.run", "rnd.study.read", "rnd.study.assess"}
    ),
    Role.EVIDENCE_CONTRIBUTOR: frozenset(
        {"criterion.read", "evidence.read", "evidence.submit", "org.read", "framework.read"}
        | {"project.read", "task.read", "task.create", "task.manage", "run.read"}
        | {"run.stop", "run.answer"}
        | {"gap.read", "studio.supervise", "org.lesson.record", "advisor.proposal.read"}
        | {"framework.published.read", "zb.procedure.read", "zb.procedure.manage"}
        | {"zb.triage.run", "roi.read", "roi.entry.manage", "agent.supervise"}
    ),
    Role.REVIEWER: frozenset(
        {
            "project.read",
            "task.read",
            "run.read",
            "run.stop",
            "org.read",
            "org.lexicon.approve",
            "org.lesson.approve",
            "framework.read",
            "framework.published.read",
            "criterion.read",
            "evidence.read",
            "evidence.approve",
            "evidence.reject",
            "evidence.conflict.resolve",
            "evidence.personal.read",
            "gap.read",
            "gap.run",
            "draft.read",
            "draft.review",
            "audit.read",
            "audit.siem.read",
            "audit.siem.approve",
            "audit.retention.read",
            "audit.retention.hold",
            "audit.retention.approve",
            "audit.tenant_exit.read",
            "audit.tenant_exit.approve",
            "studio.read",
            "studio.supervise",
            "advisor.proposal.read",
            "advisor.proposal.decide",
            "advisor.run",
            "export.create",
            "library.search",
            "zb.procedure.read",
            "zb.baseline.freeze",
            "zb.decision.approve",
            "zb.ruleset.approve",
            "roi.read",
            "roi.entry.approve",
            "roi.reference.approve",
            "agent.performance.read",
            "agent.score",
            "agent.supervise",
            "maturity.policy.approve",
            "rnd.policy.approve",
            "rnd.scan.run",
            "rnd.study.read",
            "register.matrix.read",
            "register.matrix.approve",
        }
    ),
}
# إجراءات فاعل النظام وحده (Q-80، Q-71): الصياغة عبر البوابة، وتنفيذ المهام بفئتها، وتشغيل المحركات
# الحتمية وقراءة سجل القرار (C17، T-015): السياق المالك يصرّح للمستخدم بإجرائه ثم يشغّل المحرك.
# واستيراد الملفات وقراءتها (C19، T-016) كذلك: السياق المالك يصرّح للمستخدم ثم يستورد بفاعل النظام.
SYSTEM_ACTIONS = frozenset(
    {"model.generate", "job.run.read", "job.run.export", "job.run.retention", "job.run.other",
     "engine.run", "decision_record.read", "connector.import", "imported_file.read",
     "advisor.proposal.raise", "library.agent_search"}
)  # fmt: skip
# إجراءات أمان يملكها فاعل النظام **أيضاً** إلى جانب أدوار المستخدمين (Q-210): الإيقاف الآلي لوكلاء
# مشرف معطّل يجري بهوية النظام، فلا يتراجع تعطيل يملكه المدير لأنه لا يملك ``agent.suspend``.
SYSTEM_SAFETY_ACTIONS = frozenset({"agent.suspend"})
# إجراءات الهيكل: تملكها منحة نطاق الإدارة على وحدتها وما تحتها **إن حملت ``manages_structure``**
# (Q-298 البند 3 يلغي Q-285؛ DS-02.R001 البند 1)، أياً كان دورها. منحة المستأجر أو المعيار لا تملكها
# إلا بدور يملكها.
DEPARTMENT_ACTIONS = frozenset({"org.manage"})
# إجراءات يملكها الدور بأي منحة له، أياً كان نطاقها: المورد بيانات عامة داخل المستأجر، لا معيار لها
# ولا وحدة. قراءة فقط، ولا يدخلها إجراء يكشف محتوى معيار (T-117).
ANY_SCOPE_ACTIONS = frozenset({"framework.published.read"})
# المشروع والمهمة (السياق 27، T-420): الدور في المنصة يحدد ما قد يفعله صاحبه، ودوره في المشروع يحدد
# أين. فلا تكفي منحة على الجهة كلها، ولا يهم نطاق المنحة: العضوية نطاقها. الإنشاء لمالك المعيار،
# ومن ينشئ مشروعاً يصير مالكه. و ``task_owner`` المالك البشري للمهمة. والمراجع يقرأ ولا يعدل، ومدير
# النظام خارجها كلها (ADR-003: لا يعتمد نصوصاً) [افتراض، Q-358].
# و ``starter`` عضو بدأ التشغيل، و ``asked`` عضو سُمي ليجيب عن سؤاله (T-437). ومن يوقف تشغيلاً يستأنفه
# إن كان دوره يبدأ تشغيلاً؛ والإيقاف لكل دور لأنه يقلّص ولا يوسع [افتراض، Q-363].
_MEMBERS = frozenset({"owner", "member", "task_owner", "starter"})
_CONTROLLERS = frozenset({"owner", "task_owner", "starter"})
PROJECT_ROLES: Mapping[str, frozenset[str]] = {
    "project.create": frozenset({"owner"}),
    "project.read": _MEMBERS,
    "project.manage": frozenset({"owner"}),
    "task.read": _MEMBERS,
    "task.create": _MEMBERS,
    "task.manage": frozenset({"owner", "task_owner"}),
    "run.read": _MEMBERS,
    "run.start": frozenset({"owner", "task_owner"}),
    "run.stop": _CONTROLLERS,
    "run.resume": _CONTROLLERS,
    "run.answer": _CONTROLLERS | {"asked"},
}
ACTIONS = frozenset().union(*PERMISSIONS.values()) | SYSTEM_ACTIONS | DEPARTMENT_ACTIONS
SEPARATION_OF_DUTIES = frozenset(
    {
        "evidence.approve",
        "evidence.reject",
        "evidence.conflict.resolve",
        "draft.approve",
        "draft.review",
        "zb.baseline.freeze",
        "zb.decision.approve",
        "zb.ruleset.approve",
        "org.position_link.approve",
        "roi.entry.approve",
        "roi.reference.approve",
        "agent.supervise",
        "agent.promotion.approve",
        "maturity.policy.approve",
        "rnd.policy.approve",
        "register.matrix.approve",
        "studio.approve",
        "studio.supervise",
        "audit.siem.approve",
        "audit.retention.approve",
        "audit.tenant_exit.approve",
    }
)

_R, _W = Operation.READ, Operation.WRITE
# فئة العملية لكل إجراء (C11): ما لا يغيّر حالة READ، والتغيير WRITE، والتجديد LICENSE_RENEW.
ACTION_OPERATIONS: Mapping[str, Operation] = {
    "user.read": _R, "user.create": _W, "user.role.assign": _W, "user.role.revoke": _W,
    "user.mfa.reset": _W, "user.invitation.issue": _W, "user.update": _W,
    "settings.read": _R, "settings.manage": _W,
    "sso.provider.read": _R, "sso.provider.manage": _W,
    "license.manage": Operation.LICENSE_RENEW,
    "capability.read": _R, "capability.manage": _W,
    "agent.read": _R, "agent.register": _W, "agent.manage": _W, "agent.suspend": _W,
    "agent.supervisor.assign": _W, "agent.performance.read": _R, "agent.supervise": _W,
    "agent.score": Operation.TASK_START, "agent.promotion.request": _W,
    "agent.promotion.approve": _W, "maturity.policy.manage": _W, "maturity.policy.approve": _W,
    "maturity.delegation.record": _W, "maturity.delegation.withdraw": _W,
    "rnd.policy.manage": _W, "rnd.policy.approve": _W, "rnd.scan.run": Operation.TASK_START,
    "rnd.study.read": _R, "rnd.study.assess": _W,
    "register.matrix.read": _R, "register.matrix.manage": _W, "register.matrix.approve": _W,
    "event.stream.read": _R, "event.stream.manage": _W,
    "criterion.read": _R, "evidence.read": _R, "draft.read": _R,
    "evidence.link": _W, "evidence.submit": _W, "evidence.approve": _W, "evidence.reject": _W,
    "evidence.lock": _W, "evidence.unlock": _W, "evidence.replace": _W,
    "evidence.personal.read": _R, "evidence.conflict.resolve": _W,
    "gap.read": _R, "gap.run": Operation.TASK_START, "gap.link": _W,
    "studio.read": _R, "studio.design": _W, "studio.approve": _W, "studio.supervise": _W,
    "advisor.proposal.read": _R, "advisor.proposal.decide": _W,
    "advisor.proposal.raise": _W, "advisor.run": Operation.TASK_START,
    "draft.approve": _W, "draft.review": _W, "draft.request": Operation.TASK_START,
    "model.generate": Operation.TASK_START,
    "engine.run": Operation.TASK_START, "decision_record.read": _R,
    "connector.import": _W, "imported_file.read": _R,
    "source.read": _R, "source.manage": _W,
    "org.read": _R, "org.import": _W, "org.manage": _W, "org.personal.read": _R,
    "org.lexicon.manage": _W, "org.lexicon.approve": _W,
    "org.lesson.record": _W, "org.lesson.approve": _W,
    "org.persona.manage": _W, "org.persona.approve": _W,
    "org.position_link.manage": _W, "org.position_link.approve": _W,
    "framework.read": _R, "framework.published.read": _R,
    "framework.manage": _W, "framework.publish": _W,
    "framework.extract": Operation.TASK_START, "framework.clause_assess": _W,
    "framework.reference_verify": _W, "framework.reference_approve": _W,
    "export.create": Operation.EXPORT,
    "library.search": _R, "library.agent_search": Operation.TASK_START,
    "zb.procedure.read": _R, "zb.procedure.manage": _W, "zb.baseline.freeze": _W,
    "zb.triage.run": Operation.TASK_START, "zb.decision.approve": _W,
    "zb.ruleset.manage": _W, "zb.ruleset.approve": _W,
    "roi.read": _R, "roi.entry.manage": Operation.TASK_START, "roi.entry.approve": _W,
    "roi.reference.manage": _W, "roi.reference.approve": _W,
    "job.run.read": _R, "job.run.export": Operation.EXPORT,
    "job.run.retention": Operation.RETENTION, "job.run.other": _W,
    "audit.read": Operation.AUDIT, "audit.personal.read": Operation.AUDIT,
    "audit.verify": Operation.AUDIT, "audit.export": Operation.EXPORT,
    "audit.siem.read": Operation.AUDIT, "audit.siem.stop": Operation.AUDIT,
    "audit.siem.manage": _W, "audit.siem.approve": _W,
    "audit.retention.read": Operation.AUDIT, "audit.retention.hold": Operation.AUDIT,
    "audit.retention.manage": _W, "audit.retention.approve": _W,
    "audit.tenant_exit.read": Operation.AUDIT, "audit.tenant_exit.request": Operation.EXPORT,
    "audit.tenant_exit.approve": Operation.EXPORT,
    "project.read": _R, "project.create": _W, "project.manage": _W,
    "task.read": _R, "task.create": _W, "task.manage": _W,
    "run.read": _R, "run.start": Operation.TASK_START,
    "run.stop": _W, "run.resume": Operation.TASK_START, "run.answer": Operation.TASK_START,
}  # fmt: skip
# إجراءات أمان تقلّص القدرة فلا تحجبها حالة الرخصة: إيقاف وكيل منشور يبقى متاحاً في ``expired``
# و ``clock_rollback`` و ``invalid`` (Q-165)، وفي الحالة غير المعروفة (Q-209): تعطّل خدمة الرخص لا
# يمنع إيقاف وكيل. كل إجراء غيرها يبقى فشلاً مغلقاً في الحالة غير المعروفة. وإيقاف التشغيل وإلغاؤه
# (``run.stop``، T-437) مثله: لا يبدأ شيئاً.
LICENCE_EXEMPT = frozenset({"agent.suspend", "run.stop"})
_COMPLETE = set(ACTION_OPERATIONS) == ACTIONS and (
    LICENCE_EXEMPT | SYSTEM_SAFETY_ACTIONS | set(PROJECT_ROLES) <= ACTIONS
)
if not _COMPLETE:  # pragma: no cover - يكسر الاستيراد لا التشغيل
    raise RuntimeError("لكل إجراء فئة عملية واحدة في ACTION_OPERATIONS")

LICENSE_MESSAGES: Mapping[str, str] = {
    "expired": "انتهت الرخصة ومهلة السماح؛ المتاح القراءة والتدقيق والتصدير وتجديد الرخصة",
    "clock_rollback": "ساعة الخادم أقدم من آخر وقت مسجل؛ المتاح القراءة والتدقيق والتصدير حتى "
    "تصحيحها",
    "invalid": "لا رخصة صالحة لهذا المستأجر؛ المتاح تثبيت رخصة صالحة فقط",
    "unknown": "حالة الرخصة غير معروفة؛ رُفض الإجراء",
}


DENIAL_REASONS: Mapping[str, str] = {
    "cross_tenant": "المورد لمستأجر آخر",
    "separation_of_duties": "فصل المهام: من رفع الدليل أو كتب المسودة لا يبتّ فيه",
    "no_grant": "لا منحة تغطي الإجراء في هذا النطاق",
}
# أسباب الرفض حين يتعذر القرار نفسه (فشل مغلق). الرمز بين القوسين للسجلات والدعم،
# و 403 يبقى "غير مصرح".
FAILURE_REASONS: Mapping[str, str] = {
    code: f"تعذّر قرار السياسة فرُفض الإجراء ({code})" for code in sorted(FAILURE_CODES)
}
_log = logging.getLogger("mansati.policy")
_engine: PolicyEngine | None = None


class PermissionDenied(PermissionError):
    def __init__(self, decision: Decision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


def configure_engine(engine: PolicyEngine | None) -> None:
    """يضبط محرك القرار (الاختبارات تحقن بديلاً)؛ ``None`` يعيد OPA من البيئة عند أول قرار."""
    global _engine
    _engine = engine


def _current_engine() -> PolicyEngine:
    global _engine
    if _engine is None:
        _engine = OpaEngine(OpaSettings.from_env())
    return _engine


def authorize(
    subject: Subject,
    action: str,
    resource: Resource,
    context: Mapping[str, object] | None = None,
) -> Decision:
    """القرار من OPA (T-018a). أي تعذّر ← رفض بسبب داخلي مميز (``FAILURE_REASONS``)."""
    record = Record(
        subject.tenant_id, ("system" if subject.system else "user", str(subject.user_id)),
        action, (resource.type, resource.id),
    )  # fmt: skip
    return decide("authz", _input(subject, action, resource, context or {}), record,
                  lambda result: _decision(result, action),
                  lambda code: Decision(False, FAILURE_REASONS[code]))  # fmt: skip


@dataclass(frozen=True)
class Record:
    """هوية القرار في سجل القرارات: المستأجر، والفاعل (النوع، المعرّف)، والإجراء، والمورد."""

    tenant_id: UUID
    subject: tuple[str, str]
    action: str
    resource: tuple[str, str | None]


def decide[T](
    query: str,
    document: Mapping[str, Any],
    record: Record,
    translate: Callable[[Mapping[str, Any]], tuple[T, bool, str]],
    failed: Callable[[str], T],
) -> T:
    """يسأل المحرك (``query`` من ``QUERIES``)، ويترجم النتيجة (``translate`` يعيد القيمة والقبول
    ورمز السبب، أو يرفع ``PolicyFailure``)، ويسجّل القرار. أي تعذّر، أو سجل ممتلئ ←
    ``failed(code)``."""
    result: Mapping[str, Any] = {}
    try:
        engine = _current_engine()
        result = engine.decide(document) if query == "authz" else engine.decide(document, query)
        value, allowed, reason = translate(result)
    except PolicyFailure as exc:
        value, allowed, reason = failed(exc.code), False, exc.code
    except Exception:  # فشل مغلق: خلل غير متوقع في المحرك لا يصير قبولاً
        _log.exception("policy engine raised")
        value, allowed, reason = failed("policy_error"), False, "policy_error"
    if reason in FAILURE_CODES:
        _log.error("policy decision failed closed: %s (action=%s)", reason, record.action)
    entry = decision_log.Entry.build(
        tenant_id=record.tenant_id, subject=record.subject, action=record.action,
        resource=record.resource, allowed=allowed, reason_code=reason,
        revision=result.get("revision") if reason not in FAILURE_CODES else None,
        document=document, now=datetime.now(UTC),
    )  # fmt: skip
    if decision_log.current().record(entry):
        return value
    _log.error("policy decision failed closed: policy_log_full (action=%s)", record.action)
    return failed("policy_log_full")


def _input(
    subject: Subject, action: str, resource: Resource, context: Mapping[str, object]
) -> dict[str, Any]:
    """مدخل OPA. المنح بترتيب تكرار المجموعة نفسه، فالسبب يسمي المنحة نفسها التي كان يسميها
    القرار في Python. ``submitted_by`` يُرسل فقط إن كان UUID (غيره لا يساوي فاعلاً أبداً)."""
    submitted_by = context.get("submitted_by")
    return {
        "action": action,
        "subject": {
            "user_id": str(subject.user_id),
            "tenant_id": str(subject.tenant_id),
            "system": bool(subject.system),
            "license_state": None if subject.license_state is None else subject.license_state.value,
            "grants": [{"role": g.role.value,
                        "scope": {"kind": g.scope.kind.value, "id": g.scope.id},
                        "manages_structure": g.manages_structure}
                       for g in subject.grants],
        },
        "resource": {"type": resource.type, "tenant_id": str(resource.tenant_id),
                     "id": resource.id, "criterion_id": resource.criterion_id,
                     "unit_path": None if resource.unit_path is None else list(resource.unit_path),
                     "project_role": resource.project_role},
        "context": {"submitted_by": str(submitted_by) if isinstance(submitted_by, UUID) else None},
    }  # fmt: skip


def _decision(result: Mapping[str, Any], action: str) -> tuple[Decision, bool, str]:
    """يترجم رمز OPA إلى ``Decision`` ورمز السبب للسجل. نتيجة بشكل غير متوقع ← ``policy_error``."""
    code, allowed = result.get("code"), result.get("allowed")
    if code == "granted" and allowed is True and isinstance(result.get("granted"), str):
        return Decision(True, result["granted"]), True, "granted"
    if allowed is not False:
        raise PolicyFailure("policy_error")
    if code == "unknown_action":
        return Decision(False, f"إجراء غير معروف: {action}"), False, code
    if code == "license" and isinstance(state := result.get("license_state"), str):
        return Decision(False, LICENSE_MESSAGES.get(state, state), state), False, f"license_{state}"
    if isinstance(code, str) and code in DENIAL_REASONS:
        return Decision(False, DENIAL_REASONS[code]), False, code
    raise PolicyFailure("policy_error")


def roles_with(action: str) -> list[str]:
    """الأدوار التي تملك ``action`` (بنطاق منحتها): توجيه للقارئ إلى من يفعل، لا قرار صلاحية."""
    return sorted(role.value for role, actions in PERMISSIONS.items() if action in actions)


def denial_detail(decision: Decision) -> str | dict[str, str]:
    """تفاصيل 403: رفض الرخصة برمز ثابت ``license_<الحالة>`` ورسالة، وغيره "غير مصرح" وحده."""
    if decision.license_state is None:
        return "غير مصرح"
    return {"code": f"license_{decision.license_state}", "message": decision.reason}


def require(
    subject: Subject,
    action: str,
    resource: Resource,
    context: Mapping[str, object] | None = None,
) -> None:
    """مثل ``authorize`` لكنه يرفع ``PermissionDenied`` عند الرفض."""
    decision = authorize(subject, action, resource, context)
    if not decision.allowed:
        raise PermissionDenied(decision)
