import type { PublicKeyCredentialCreationOptionsJSON, PublicKeyCredentialRequestOptionsJSON } from "@simplewebauthn/browser";

export interface User {
  account: string;
  level: string;
}

export type Challenge = { challenge: string } & (
  | { method: "register_webauthn"; options: PublicKeyCredentialCreationOptionsJSON }
  | { method: "webauthn"; options: PublicKeyCredentialRequestOptionsJSON }
  | { method: "register_totp"; setup_key: string }
  | { method: "totp" }
);

export interface AlertRecord {
  id: number;
  type: string;
  severity: string;
  content: string;
  created_at: string;
}

export interface Operation {
  operation_no: string;
  batch_no: string | null;
  type: string;
  created_at: string;
  status: string;
  reversible: boolean;
}

export interface Workspace {
  modules: string[];
  low_stock: {id: number; component: string; production: string; warning_quantity: string; unit: string}[];
  spot_check_due: {id: number; component: string; material_id: number}[];
  can_manage_accounts: boolean;
  can_edit_accounts: boolean;
  composition_pending_count: number;
  can_issue_intake: boolean;
  can_stop: boolean;
  can_resolve_alert: boolean;
  stopped: boolean;
  alerts: AlertRecord[];
  operations: Operation[];
  approvals: { id: number; operation_key: string; created_at: string }[];
  backups: Record<string, { status: string; last_success_at?: string; bytes?: number; objects?: number }>;
}

export interface FieldChange {
  table_name: string;
  record_id: number;
  field_name: string;
  old_value: unknown;
  new_value: unknown;
}

export interface UndoPreview {
  reversible: boolean;
  batch_no: string | null;
  changes: FieldChange[];
  external_impacts: unknown[];
  shopify_reversal: {action: string; target: string; value: string | number | boolean}[];
  shopify_sync: {status: string; batch_status: string; failure: string | null}[];
  undo_blocked: string | null;
  conflicts: { table: string; record_id: number }[];
}

export type SearchResult = {
  module: string;
  kind: string;
} & ({ reference: string } | { valid: boolean });

export class ApiError extends Error {
  constructor(readonly code: string, readonly details?: Record<string, unknown>) {
    super(code);
  }
}

export async function api<T>(path: string, body?: object) {
  const response = await fetch(`/admin/v1${path}`, {
    method: body ? "POST" : "GET",
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const result = await response.json();
  if (!response.ok) throw new ApiError(result.error?.code ?? "internal_error", result.error?.details);
  return result as T;
}
