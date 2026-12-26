/**
 * هيكل الديوان: رأس بالجهة والحساب، وتنقل بأربعة مواضع (يصير شريطاً أسفل الهاتف)، ومحتوى. الشاشات
 * القائمة تفتح داخله كما هي. ما يُخفى هنا تجميل، والمنع في الخادم.
 */
import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { SessionInfo } from "../api/identity";
import { Latin, Link } from "../components/ui";
import { navigate, usePathname, useQuery } from "../nav";
import { can } from "../permissions";
import { useSession } from "../session";
import { PLATFORM_NAME } from "../strings";
import { otherPlaces } from "./places";
import type { Theme } from "./theme";

/** معاملات تفتح شاشة أخرى في المسار نفسه: عندها ينتقل التركيز إلى المحتوى. */
const PLACES = ["view", "item", "conflict", "draft", "project"];

const ICONS = {
  today: "M4 11.5 12 5l8 6.5M6.5 10v9h11v-9M10 19v-5h4v5",
  projects: "M4 7h5l2 2h9v10H4z",
  approvals: "M5 5h14v14H5zM8.5 12l2.5 2.5 4.5-5",
  open: "M6 9l6 6 6-6",
  more: "M5 6h5v5H5zM14 6h5v5h-5zM5 14h5v5H5zM14 14h5v5h-5z",
};

const Icon = ({ name }: { name: keyof typeof ICONS }) => (
  <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
    <path d={ICONS[name]} />
  </svg>
);

/** زر يفتح لوحة: تُغلق بـ Escape أو بالخروج منها أو بالانتقال، ويعود التركيز إلى زرها مع Escape. */
function Disclosure({ className, label, current, place, children }: {
  className: string;
  label: ReactNode;
  current?: boolean;
  /** الموضع الحالي: تغيّره يغلق اللوحة. */
  place: string;
  children: ReactNode;
}) {
  const id = useId();
  const [openAt, setOpenAt] = useState<string | null>(null);
  const open = openAt === place;
  const button = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: Event) => {
      if (event.target instanceof Node && !box.current?.contains(event.target)) setOpenAt(null);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpenAt(null);
      button.current?.focus();
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);
  return (
    <div className={className} ref={box}>
      <button type="button" ref={button} aria-expanded={open} aria-controls={id} data-current={current || undefined}
        onClick={() => setOpenAt(open ? null : place)}>
        {label}
      </button>
      <div id={id} hidden={!open} className="dw-panel">
        {children}
      </div>
    </div>
  );
}

export function DiwanShell({ info, theme, onTheme, children }: {
  info: SessionInfo;
  theme: Theme;
  onTheme: () => void;
  children: ReactNode;
}) {
  const { logout } = useSession();
  const pathname = usePathname();
  const query = useQuery();
  const place = [pathname, ...PLACES.map((key) => query.get(key))].join("|");
  const main = useRef<HTMLElement>(null);
  const groups = otherPlaces(info);
  const elsewhere = groups.some((g) => g.places.some((p) => p.path === pathname));

  useEffect(() => {
    main.current?.focus();
    window.scrollTo(0, 0);
  }, [place]);

  return (
    <div className="dw">
      <a className="skip" href="#main">
        تخطَّ إلى المحتوى
      </a>
      <header className="dw-top">
        <p className="dw-brand">{PLATFORM_NAME}</p>
        <p className="dw-org">
          <bdi>{info.tenant_name}</bdi>
        </p>
        <button type="button" onClick={onTheme}>
          {theme === "dark" ? "المظهر الفاتح" : "المظهر الداكن"}
        </button>
        <Disclosure className="dw-account" label={<><bdi>{info.display_name}</bdi><Icon name="open" /></>} place={place}>
          <p>
            <Latin>{info.email}</Latin>
          </p>
          <ul>
            <li>
              <Link to="/account/password">تغيير كلمة المرور</Link>
            </li>
            <li>
              <button type="button" className="link-button"
                onClick={() => void logout().then(() => navigate("/login?notice=logged_out"))}>
                تسجيل الخروج
              </button>
            </li>
          </ul>
        </Disclosure>
      </header>
      <nav aria-label="التنقل الرئيسي" className="dw-rail">
        <ul>
          <li>
            <Link to="/">
              <Icon name="today" />
              اليوم
            </Link>
          </li>
          {can(info, "project.read") ? (
            <li>
              <Link to="/projects">
                <Icon name="projects" />
                المشاريع
              </Link>
            </li>
          ) : null}
          <li>
            <Link to="/approvals">
              <Icon name="approvals" />
              الاعتماد
            </Link>
          </li>
          <li>
            <Disclosure className="dw-more" current={elsewhere} place={place}
              label={<><Icon name="more" />الشاشات</>}>
              {groups.map((g) => (
                <section key={g.title} aria-label={g.title}>
                  <h2>{g.title}</h2>
                  <ul>
                    {g.places.map((p) => (
                      <li key={p.path}>
                        <Link to={p.path}>{p.title}</Link>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </Disclosure>
          </li>
        </ul>
      </nav>
      <main id="main" ref={main} tabIndex={-1} className="dw-main">
        {children}
      </main>
    </div>
  );
}
