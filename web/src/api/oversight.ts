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

export const oversight = {
  audit: (query: Record<string, string>) => request<AuditPage>("GET", withQuery("/audit", query)),
};
