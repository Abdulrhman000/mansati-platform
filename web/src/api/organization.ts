/** الهيكل المؤسسي (C2). */
import { withQuery } from "../nav";
import { request } from "./client";

export interface Unit {
  id: string;
  code: string;
  name_ar: string;
  level: string;
  parent_id: string | null;
  status?: string;
}

export interface Position {
  id: string;
  code: string;
  title_ar: string;
  unit_id: string;
}

export interface Graph {
  units: Unit[];
  positions: Position[];
  people: { id: string; name_ar: string; position_id: string | null }[];
  masked: boolean;
}

type Entity = "units" | "positions" | "people" | "links" | "mandates" | "sops" | "steps" | "raci";
export type ImportResult = { raci_marked: number; ignored_sheets: string[] } & Partial<
  Record<Entity, { created: number; updated: number }>
>;

export const organization = {
  graph: (root: string, inactive: boolean) =>
    request<Graph>("GET", withQuery("/org/graph", { root: root || null, include_inactive: inactive ? "true" : null })),
  importFile: (file: File, entity: string | null) =>
    request<ImportResult>("POST", withQuery("/org/import", { entity }), file),
};
