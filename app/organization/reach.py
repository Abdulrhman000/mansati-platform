"""الوحدات التي تصل إليها منح الإدارة لإجراء بعينه (T-117؛ DS-02.R001، Q-180).

منحة على وحدة تغطي ما تحتها، فقرار واحد من ``authorize`` لكل وحدة **ممنوحة** يكفي: ما يقبله على
الوحدة يقبله على كل ما تحتها، لأن مسار كل منها يمر بها. وما تحتها يُقرأ باستعلام واحد. البديل
(قرار لكل وحدة لها أدلة) كلّف جهة من 500 وحدة ثواني في كل قراءة.
"""

from __future__ import annotations

from uuid import UUID

from app.organization.record import unit_path, units_under
from app.policy.api import Resource, ScopeKind, Subject, authorize
from app.shared.tenancy import Connection


def reach(conn: Connection, subject: Subject, action: str, resource_type: str) -> set[str]:
    """معرّفات الوحدات (النشطة وغيرها) التي تغطيها منح الإدارة لهذا الإجراء، داخل
    ``tenant_scope``. لا تشمل منح الجهة والمعيار: المستدعي يسأل عنهما بمورده."""
    roots = []
    for unit in sorted(
        {g.scope.id for g in subject.grants if g.scope.kind is ScopeKind.DEPARTMENT}
    ):
        path = unit_path(conn, UUID(unit))
        resource = Resource(resource_type, subject.tenant_id, unit_path=path)
        if path is not None and authorize(subject, action, resource).allowed:
            roots.append(UUID(unit))
    return {str(u) for u in units_under(conn, roots)} if roots else set()
