/** ما نُسخ من الخادم إلى الواجهة يطابق مصدره في المستودع، فلا يتباعدان بصمت. */
import { describe, expect, it } from "vitest";
import policy from "../../../app/policy/rego/mansati/tables/data.json?raw";
import draftSchema from "../../../docs/architecture/03-data-contracts/draft-section.schema.json?raw";
import auditSchema from "../../../docs/architecture/03-data-contracts/audit-event.schema.json?raw";
import entitlement from "../../../app/policy/capability/entitlement.py?raw";
import critiqueSchema from "../../../docs/architecture/03-data-contracts/editorial-critique.schema.json?raw";
import duties from "../../../app/organization/duties.py?raw";
import orgLabels from "../../../app/organization/labels.py?raw";
import registry from "../../../app/framework/registry.py?raw";
import exportTexts from "../../../app/reports/export/texts.py?raw";
import exportContent from "../../../app/reports/export/content.py?raw";
import register from "../../../config/register/register-matrix.json?raw";
import type { SessionInfo } from "../api/identity";
import { ACTIVATIONS, ACTOR_TYPES, AUDIENCES, AUDIT_OUTCOMES, CAPABILITIES, CONNECTORS, DEPLOYMENTS, ENTITLEMENT_PROBLEMS, PACKS, QUOTAS, CRITIQUE_KINDS, DOCUMENT_TYPES, DRAFT_STATUS, FINDING_CATEGORIES, FINDING_FIELDS, PURPOSES, RACI_REVIEW, RACI_ROLES, SITUATIONS, TASK_CLASSES } from "../labels";
import { ACTION_ROLES, byUnitOnly, can, canForTenant, onCriterion, ownUnits } from "../permissions";
import { SESSION } from "./helpers";

type Named = Record<string, { label_ar: string; audience?: string | null; situation?: string | null }>;
const labels = (rows: Named) => Object.fromEntries(Object.entries(rows).map(([k, v]) => [k, v.label_ar]));

describe("مطابقة المصدر", () => {
  it("أدوار كل إجراء كما في حزمة السياسة", () => {
    const { permissions } = JSON.parse(policy) as { permissions: Record<string, string[]> };
    for (const [action, roles] of Object.entries(ACTION_ROLES)) {
      const holders = Object.keys(permissions).filter((role) => permissions[role]?.includes(action));
      expect([action, [...roles].sort()]).toEqual([action, holders.sort()]);
    }
  });

  it("أغراض سجل المراجع وأسماؤها", () => {
    const block = registry.slice(registry.indexOf("PURPOSES: Mapping"));
    const rows = [...block.slice(0, block.indexOf("\n}")).matchAll(/"([a-z_]+)": "([^"]+)"/g)];
    expect(PURPOSES).toEqual(Object.fromEntries(rows.map((m) => [m[1], m[2]])));
  });

  it("فئات ملاحظات التدقيق وحقولها كما في ملف التقرير", () => {
    const pairs = (source: string, name: string) => {
      const block = source.slice(source.indexOf(`\n${name} = {`));
      return Object.fromEntries([...block.slice(0, block.indexOf("}")).matchAll(/"(\w+)": "([^"]+)"/g)].map((m) => [m[1], m[2]]));
    };
    expect(FINDING_CATEGORIES).toEqual(pairs(exportTexts, "CATEGORIES"));
    expect(FINDING_FIELDS).toEqual(pairs(exportContent, "FINDING_TEXTS"));
  });

  it("أنواع المهام وأدوار RACI وأسباب مراجعتها كما في الهيكل", () => {
    const line = (name: string) => {
      const at = orgLabels.indexOf(`${name}: Mapping`);
      return Object.fromEntries([...orgLabels.slice(at, orgLabels.indexOf("}", at)).matchAll(/"(\w+)": "([^"]+)"/g)].map((m) => [m[1], m[2]]));
    };
    expect(TASK_CLASSES).toEqual(line("TASK_CLASS_AR"));
    expect(RACI_ROLES).toEqual(line("ROLE_AR"));
    const at = duties.indexOf("reasons: Mapping[str, bool] = {");
    const codes = [...duties.slice(at, duties.indexOf("}", at)).matchAll(/"(\w+)":/g)].map((m) => m[1]);
    expect(Object.keys(RACI_REVIEW)).toEqual(codes);
  });

  it("أنواع الفاعل ونتائج التدقيق كما في عقده", () => {
    const { properties } = JSON.parse(auditSchema) as { properties: { actor: { properties: { type: { enum: string[] } } }; outcome: { enum: string[] } } };
    expect(Object.keys(ACTOR_TYPES)).toEqual(properties.actor.properties.type.enum);
    expect(Object.keys(AUDIT_OUTCOMES)).toEqual(properties.outcome.enum);
  });

  it("لكل قدرة وحزمة وموصل وبيئة في ملفات الباقات وسم، ولكل حصة ومانع", () => {
    const tiers = Object.values(import.meta.glob("../../../config/tiers/*.yaml", { query: "?raw", import: "default", eager: true })).map(String).join("\n");
    const listed = (key: string) => [...tiers.matchAll(new RegExp(`${key}: \\[([^\\]]+)\\]`, "g"))].flatMap((m) => (m[1] ?? "").split(",").map((v) => v.trim()));
    const same = (labels: Record<string, string>, found: string[]) => expect(Object.keys(labels).sort()).toEqual([...new Set(found)].sort());
    same(CAPABILITIES, [...tiers.matchAll(/- name: (\S+)/g)].map((m) => String(m[1])));
    same(PACKS, listed("allowed"));
    same(CONNECTORS, listed("connectors"));
    same(DEPLOYMENTS, listed("deployment"));
    same(ACTIVATIONS, listed("activations"));
    const limits = entitlement.slice(entitlement.indexOf("limits: dict["));
    same(QUOTAS, [...limits.slice(0, limits.indexOf("}")).matchAll(/^ +"(\w+)": /gm)].map((m) => String(m[1])));
    same(ENTITLEMENT_PROBLEMS, [...entitlement.matchAll(/_denied\(status, tenant_id, "(\w+)"\)/g)].map((m) => String(m[1])));
  });

  it("حالات المسودة كما في عقدها", () => {
    const schema = JSON.parse(draftSchema) as { properties: { status: { enum: string[] } } };
    expect(Object.keys(DRAFT_STATUS).sort()).toEqual([...schema.properties.status.enum].sort());
  });

  it("أنواع ملاحظات الناقد كما في عقدها", () => {
    const schema = JSON.parse(critiqueSchema) as {
      properties: { notes: { items: { properties: { kind: { enum: string[] } } } } };
    };
    expect(Object.keys(CRITIQUE_KINDS)).toEqual(schema.properties.notes.items.properties.kind.enum);
  });

  it("أنواع المستندات وقراؤها ومواقفها", () => {
    const matrix = JSON.parse(register) as { document_types: Named; audiences: Named; situations: Named };
    expect(AUDIENCES).toEqual(labels(matrix.audiences));
    expect(SITUATIONS).toEqual(labels(matrix.situations));
    expect(DOCUMENT_TYPES).toEqual(
      Object.fromEntries(
        Object.entries(matrix.document_types).map(([k, v]) => [
          k,
          { label: v.label_ar, audience: v.audience, situation: v.situation },
        ]),
      ),
    );
  });
});

describe("ما يُعرض بحسب النطاق", () => {
  const as = (scope_kind: string, scope_id: string): SessionInfo => ({
    ...SESSION,
    roles: [{ role: "criterion_owner", scope_kind, scope_id }],
  });

  it("المعيار لمعياره وحده، والجهة للكل، والإدارة يحسمها الخادم", () => {
    expect(can(as("criterion", "F:1"), "gap.link", "F:1")).toBe(true);
    expect(can(as("criterion", "F:1"), "gap.link", "F:2")).toBe(false);
    expect(can(as("criterion", "F:1"), "gap.link")).toBe(true);
    expect(can(as("department", "u1"), "gap.link", "F:2")).toBe(true);
    expect(canForTenant(as("criterion", "F:1"), "gap.run")).toBe(false);
    expect(canForTenant(as("tenant", ""), "gap.run")).toBe(true);
    expect(can(as("tenant", ""), "evidence.approve")).toBe(false);
    expect(ownUnits(as("department", "u1"))).toEqual(["u1"]);
    expect(byUnitOnly(as("department", "u1"), "gap.link")).toBe(true);
    expect(byUnitOnly(as("criterion", "F:1"), "gap.link")).toBe(false);
    expect(byUnitOnly(as("department", "u1"), "evidence.submit")).toBe(false);
    expect(onCriterion(as("tenant", ""), "evidence.lock", "F:1")).toBe(true);
    expect(onCriterion(as("criterion", "F:1"), "evidence.lock", "F:1")).toBe(true);
    expect(onCriterion(as("criterion", "F:1"), "evidence.lock", "F:2")).toBe(false);
    expect(onCriterion(as("department", "u1"), "evidence.lock", "F:1")).toBe(false);
  });
});
