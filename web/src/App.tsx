/** التوجيه: صفحات عامة (الدخول، والدعوة، وإعادة التسجيل، والعودة من SSO)، وما عداها خلف الجلسة. */
import { useEffect } from "react";
import type { JSX } from "react";
import { AREAS } from "./areas";
import { diwanOn } from "./diwan/flag";
import { DiwanShell } from "./diwan/Shell";
import { Projects } from "./diwan/Projects";
import { useTheme } from "./diwan/theme";
import { Today } from "./diwan/Today";
import { ErrorAlert, Status } from "./components/ui";
import { navigate, usePathname } from "./nav";
import type { SessionInfo } from "./api/identity";
import { Approvals } from "./screens/Approvals";
import { Audit } from "./screens/Audit";
import { Capabilities } from "./screens/Capabilities";
import { Cockpit } from "./screens/Cockpit";
import { Drafts } from "./screens/Drafts";
import { Enrolment } from "./screens/Enrolment";
import { Evidence } from "./screens/Evidence";
import { Frameworks } from "./screens/Frameworks";
import { Gaps } from "./screens/Gaps";
import { Library } from "./screens/Library";
import { Login } from "./screens/Login";
import { Password } from "./screens/Password";
import { Reports } from "./screens/Reports";
import { Home, NotFound, Placeholder, Shell } from "./screens/Shell";
import { Structure } from "./screens/Structure";
import { Rnd } from "./screens/Rnd";
import { Studio } from "./screens/Studio";
import { SsoCallback } from "./screens/SsoCallback";
import { Users } from "./screens/Users";
import { ZeroBureaucracy } from "./screens/ZeroBureaucracy";
import { isSystemAdmin, useSession } from "./session";
import { errorMessage } from "./strings";

const PUBLIC: Record<string, () => JSX.Element> = {
  "/invite": () => <Enrolment kind="invitation" />,
  "/mfa-reset": () => <Enrolment kind="mfa_reset" />,
  "/sso/callback": () => <SsoCallback />,
};

/** مساحات لها شاشة؛ وغيرها يعرض «قيد البناء». */
const SCREENS: Record<string, (props: { info: SessionInfo }) => JSX.Element> = {
  "/organization": Structure,
  "/frameworks": Frameworks,
  "/library": Library,
  "/evidence": Evidence,
  "/gaps": Gaps,
  "/reports": Drafts,
  "/premium-reports": Reports,
  "/audit": Audit,
  "/cockpit": Cockpit,
  "/studio": Studio,
  "/approvals": Approvals,
  "/zero-bureaucracy": ZeroBureaucracy,
  "/rnd": Rnd,
  "/capabilities": Capabilities,
};

export function App() {
  const pathname = usePathname();
  const { state } = useSession();
  const diwan = diwanOn();
  const { theme, toggle } = useTheme(diwan);
  const publicPage = PUBLIC[pathname];
  const anonymous = state.status === "anonymous";
  const needsLogin = !publicPage && pathname !== "/login" && anonymous && !state.error;

  useEffect(() => {
    if (needsLogin) navigate("/login", { replace: true });
    if (pathname === "/login" && state.status === "authenticated") navigate("/", { replace: true });
  }, [needsLogin, pathname, state.status]);

  if (publicPage) return publicPage();
  if (state.status === "loading") return <Status>جارٍ التحميل…</Status>;
  if (state.status === "anonymous") {
    if (pathname === "/login") return <Login />;
    return state.error ? <ErrorAlert message={errorMessage(state.error)} /> : null;
  }
  const { info } = state;
  const Screen = SCREENS[pathname];
  const area = AREAS.find((a) => a.path === pathname);
  let page: JSX.Element;
  if (pathname === "/" || pathname === "/login") page = diwan ? <Today info={info} /> : <Home info={info} />;
  else if (diwan && pathname === "/projects") page = <Projects info={info} />;
  else if (Screen) page = <Screen info={info} />;
  else if (area && !diwan) page = <Placeholder title={area.title} component={area.component} />;
  else if (pathname === "/users" && isSystemAdmin(info)) page = <Users selfId={info.user_id} />;
  else if (pathname === "/account/password") page = <Password userId={info.user_id} />;
  else page = <NotFound />;
  if (diwan)
    return (
      <DiwanShell info={info} theme={theme} onTheme={toggle}>
        {page}
      </DiwanShell>
    );
  return <Shell info={info}>{page}</Shell>;
}
