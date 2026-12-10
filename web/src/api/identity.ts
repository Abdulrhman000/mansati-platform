/** عقود نقاط الهوية (app/identity/auth_routes.py و routes.py) كما هي، بلا حقول مخترعة. */
import { request, setCsrfToken } from "./client";

export type SessionState = "mfa_pending" | "active";

export interface SessionOut {
  state: SessionState;
  csrf_token: string;
  recovery_codes: string[];
}

export interface Grant {
  role: string;
  scope_kind: string;
  scope_id: string;
}

export interface SessionInfo {
  user_id: string;
  email: string;
  display_name: string;
  tenant_id: string;
  tenant_slug: string;
  tenant_name: string;
  roles: Grant[];
  mfa_enabled: boolean;
  csrf_token: string;
}

export interface Enrollment {
  secret: string;
  provisioning_uri: string;
}

export interface RecoveryCodes {
  recovery_codes: string[];
}

export interface User {
  id: string;
  email: string;
  display_name: string;
  status: string;
  roles: Grant[];
}

/** مزود SSO كما تعيده نقطة الاكتشاف العامة: المعرّف والاسم المعروض فقط (Q-108). */
export interface DiscoveredProvider {
  id: string;
  name: string;
}

export interface ChangeResult {
  changed: boolean;
}

export type Purpose = "invitation" | "mfa_reset";

export interface Invitation {
  token: string;
  path: string;
  expires_at: string;
  purpose: Purpose;
}

export interface UserInvited extends User {
  invitation: Invitation;
}

async function withCsrf(promise: Promise<SessionOut>): Promise<SessionOut> {
  const out = await promise;
  setCsrfToken(out.csrf_token);
  return out;
}

/** معرّف مزود SSO بين البدء وصفحة العودة (sessionStorage؛ ليس سراً). */
export const SSO_PROVIDER_KEY = "mansati.sso.provider";

const enc = encodeURIComponent;

export const identity = {
  login: (tenant: string, email: string, password: string) =>
    withCsrf(request<SessionOut>("POST", "/auth/login", { tenant, email, password })),
  verifyMfa: (code: string) => withCsrf(request<SessionOut>("POST", "/auth/mfa/verify", { code })),
  session: async () => {
    const info = await request<SessionInfo>("GET", "/auth/session");
    setCsrfToken(info.csrf_token);
    return info;
  },
  logout: () => request<undefined>("POST", "/auth/logout"),
  invitationBegin: (token: string) => request<Enrollment>("POST", "/auth/invitation/begin", { token }),
  invitationAccept: (token: string, password: string, code: string) =>
    request<RecoveryCodes>("POST", "/auth/invitation/accept", { token, password, code }),
  reenrollBegin: (token: string) => request<Enrollment>("POST", "/auth/mfa/reenroll/begin", { token }),
  reenroll: (token: string, password: string, code: string) =>
    request<RecoveryCodes>("POST", "/auth/mfa/reenroll", { token, password, code }),
  ssoDiscover: (tenant: string) =>
    request<{ providers: DiscoveredProvider[] }>("GET", `/auth/sso/discover?tenant=${enc(tenant)}`),
  ssoStart: (providerId: string, tenant: string) =>
    request<{ authorization_url: string }>(
      "GET",
      `/auth/sso/${enc(providerId)}/start?tenant=${enc(tenant)}`,
    ),
  ssoCallback: (providerId: string, state: string, code: string) =>
    withCsrf(request<SessionOut>("POST", `/auth/sso/${enc(providerId)}/callback`, { state, code })),
  listUsers: () => request<User[]>("GET", "/users"),
  createUser: (email: string, display_name: string) =>
    request<UserInvited>("POST", "/users", { email, display_name }),
  updateUser: (id: string, patch: { display_name?: string; status?: "active" | "disabled" }) =>
    request<User>("PATCH", `/users/${enc(id)}`, patch),
  reissueInvitation: (id: string) => request<Invitation>("POST", `/users/${enc(id)}/invitation`),
  resetMfa: (id: string) => request<Invitation>("POST", `/users/${enc(id)}/mfa/reset`),
  assignRole: (id: string, grant: Grant) =>
    request<ChangeResult>("POST", `/users/${enc(id)}/roles`, grant),
  revokeRole: (id: string, grant: Grant) =>
    request<ChangeResult>("POST", `/users/${enc(id)}/roles/revoke`, grant),
  changePassword: (id: string, current_password: string, new_password: string) =>
    request<undefined>("POST", `/users/${enc(id)}/password`, { current_password, new_password }),
};
