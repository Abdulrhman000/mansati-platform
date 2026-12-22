/** سجل التدقيق (C10)، والقدرات والباقة (C15). */
import { withQuery } from "../nav";
import { request } from "./client";

export interface AuditEvent {
  seq: number;
  id: string;
  occurred_at: string;
  actor: { type: string; id: string; ip?: string | null };
  action: string;
  resource: { type: string; id?: string | null };
  outcome: string;
  details?: Record<string, unknown> | null;
}

export interface AuditPage {
  items: AuditEvent[];
  next_cursor: number | null;
  /** معرّف الفاعل وعنوانه محجوبان عن هذا القارئ. */
  masked: boolean;
}

export interface Capability {
  name: string;
  enabled: boolean;
  activation: string;
  activations: string[];
  monthly_token_cap: number | null;
  cap_ceiling: number | null;
  threshold: { metric: string; direction: string; value: string } | null;
}

export interface Entitlements {
  license_state: string;
  problem: string | null;
  tier_name_ar: string | null;
  quotas: Record<string, number | null>;
  packs: string[];
  connectors: string[];
  deployment: string[];
  capabilities: Capability[];
  outside_tier: string[];
}

export const oversight = {
  capabilities: () => request<Entitlements>("GET", "/admin/capabilities"),
  setCapability: (name: string, body: Record<string, unknown>) =>
    request<Entitlements>("PATCH", `/admin/capabilities/${name}`, body),
  audit: (query: Record<string, string>) => request<AuditPage>("GET", withQuery("/audit", query)),
};
