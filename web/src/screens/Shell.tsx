/** القشرة بعد الدخول: رابط تخطٍّ، ورأس بهوية المستأجر (DS-12.R006)، وتنقل رئيسي، ومحتوى. */
import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import type { SessionInfo } from "../api/identity";
import { AREAS } from "../areas";
import { Latin, Link } from "../components/ui";
import { navigate, usePathname, useQuery } from "../nav";
import { isSystemAdmin, useSession } from "../session";
import { PLATFORM_NAME } from "../strings";

/** معاملات تفتح شاشة أخرى في المسار نفسه، بخلاف ما يصفّيها (الإطار). */
const PLACES = ["view", "item", "conflict", "draft"];

export function Shell({ info, children }: { info: SessionInfo; children: ReactNode }) {
  const { logout } = useSession();
  const pathname = usePathname();
  const query = useQuery();
  const place = [pathname, ...PLACES.map((key) => query.get(key))].join("|");
  const main = useRef<HTMLElement>(null);

  useEffect(() => {
    // نقل التركيز إلى المحتوى عند تغيّر الصفحة (قارئات الشاشة ولوحة المفاتيح).
    main.current?.focus();
  }, [place]);

  return (
    <div className="shell">
      <a className="skip" href="#main">
        تخطَّ إلى المحتوى
      </a>
      <header className="topbar">
        <p className="brand">
          {PLATFORM_NAME} · <bdi>{info.tenant_name}</bdi>
        </p>
        <p className="who">
          <bdi>{info.display_name}</bdi> (<Latin>{info.email}</Latin>)
        </p>
        <button
          type="button"
          onClick={() => void logout().then(() => navigate("/login?notice=logged_out"))}
        >
          تسجيل الخروج
        </button>
      </header>
      <nav aria-label="التنقل الرئيسي" className="sidenav">
        <ul>
          <li>
            <Link to="/">الرئيسية</Link>
          </li>
          {AREAS.map((area) => (
            <li key={area.path}>
              <Link to={area.path}>{area.title}</Link>
            </li>
          ))}
          {isSystemAdmin(info) ? (
            <li>
              <Link to="/users">المستخدمون</Link>
            </li>
          ) : null}
          <li>
            <Link to="/account/password">تغيير كلمة المرور</Link>
          </li>
        </ul>
      </nav>
      <main id="main" ref={main} tabIndex={-1} className="content">
        {children}
      </main>
    </div>
  );
}

export function Home({ info }: { info: SessionInfo }) {
  return (
    <>
      <h1>
        مرحباً، <bdi>{info.display_name}</bdi>
      </h1>
      <p>
        الجهة: <bdi>{info.tenant_name}</bdi> (<Latin>{info.tenant_slug}</Latin>)
      </p>
      <p>اختر مساحة من قائمة التنقل. المساحات تُبنى تباعاً في مراحل الإصدار.</p>
    </>
  );
}

export function Placeholder({ title, component }: { title: string; component: string }) {
  return (
    <>
      <h1>{title}</h1>
      <p>
        هذه المساحة قيد البناء (المكوّن <Latin>{component}</Latin>). لا وظائف فيها بعد.
      </p>
    </>
  );
}

export function NotFound() {
  return (
    <>
      <h1>الصفحة غير موجودة</h1>
      <Link to="/">العودة إلى الرئيسية</Link>
    </>
  );
}
