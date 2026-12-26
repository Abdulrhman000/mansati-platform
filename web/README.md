# web: الواجهة (C14)

React + TypeScript بـ Vite، العربية أولاً و RTL (`<html lang="ar" dir="rtl">`)، مع عزل BiDi للأرقام والرموز
اللاتينية (`<bdi>` و `unicode-bidi: isolate`)، و WCAG 2.1 AA (تسميات، وترتيب تركيز، وتباين، ولوحة مفاتيح).

## ما بُني في T-011
- **الدخول:** كلمة المرور ثم TOTP عند `mfa_pending`، أو رمز استرداد عبر `/auth/mfa/verify` نفسها.
- **قبول الدعوة** `/invite#<token>` و**إعادة تسجيل MFA** `/mfa-reset#<token>` (Q-37): الرمز يُقرأ من الـ fragment
  ثم يُمحى بـ `history.replaceState`. سر TOTP يُعرض نصاً مع رابط `otpauth://` (بلا مكتبة QR).
- **SSO:** البدء من `/login?tenant=<slug>&sso=<provider_id>`، وصفحة `/sso/callback` لـ OIDC (`code` و `state` ← POST)
  و SAML (`?saml=active|mfa_pending|failed`) (Q-43، Q-51).
- **الجلسة:** `GET /auth/session` عند البدء (Q-21)؛ cookie `HttpOnly` وحده، ولا شيء في localStorage.
  رمز CSRF في الذاكرة (وإلا من cookie `__Host-mansati_csrf`) يُرسل في `X-CSRF-Token` مع كل طلب يغيّر حالة.
- **إدارة المستخدمين** (`/users`، لمدير النظام): القائمة، والدعوة، والتعديل والتعطيل، وإعادة إصدار الدعوة،
  وإعادة تعيين MFA؛ الرابط لمرة واحدة يُعرض مرة. **تغيير كلمة المرور** (`/account/password`).
- **T-026a:** الدخول الموحّد بلا رابط من المدير: زر "عرض طرق الدخول الموحّد لجهتك" يسأل `GET /auth/sso/discover`
  ثم يبدأ بالمزود المختار (Q-108)؛ و**منح الأدوار وسحبها** من لوحة "الأدوار" لكل مستخدم غير المدير نفسه (Q-112).
- **أغلفة فارغة** بتنقل لمساحات C14 الأخرى (`src/areas.ts`)؛ شاشاتها في مهامها.

## هيكل الديوان (T-430)
- **التشغيل في الحاوية:** `WEB_SHELL=diwan` في `.env` ثم `docker compose up -d web`، بلا بناء. الأصل `classic`، والتراجع
  إعادته بالأمر نفسه. أي قيمة أخرى توقف إقلاع `web` بسببها في سجله. nginx يبدل سطر `mansati-shell` في الصفحة وحده،
  فلا سكربت مضمّن ولا تغيير في CSP.
- **في التطوير** (`npm run dev`): غيّر سطر `mansati-shell` في `index.html`، ولا تودع التغيير.
- **الهوية:** `src/diwan/tokens.css` وحده: الألوان للمظهرين، والخط، والمقاسات، والمسافات، والاستدارة، والظل،
  والحركة. الشاشات القائمة تأخذ متغيراتها منه، ويفشل `diwan-tokens.test.ts` مع لون خارجه أو زوج دون AA.
- **ما فيه:** «اليوم»، والمشاريع (`/projects?project=<id>&task=<id>`) على `src/api/work.ts`، وبقية الشاشات كما هي.
- **المظهر:** إعداد الجهاز حتى يختار المستخدم، ويبقى اختياره ما بقيت النافذة (`sessionStorage`).

## الأوامر
```
npm ci                 # من package-lock.json وحده (بصمات integrity)، بلا سكربتات تثبيت (.npmrc)
npm run lint           # eslint مع jsx-a11y و react-hooks
npm run typecheck      # tsc --noEmit
npm test               # vitest (fetch مُحاكى فقط)، و npm run coverage بحد 90%
npm audit --omit=dev
npm run build          # dist/ (تخدمه صورة docker/web.Dockerfile)
```
التطوير: `npm run dev` يمرر `/api` إلى `http://127.0.0.1:8000` (منفذ `API_PORT` في `.env.example`).

## التبعيات
تشغيل: `react` و `react-dom` فقط. البقية تطوير (البناء، والأنواع، والاختبار، و lint، و axe-core). كلها بإصدار
دقيق، ومحلولة بتاريخ `--before=2026-11-25` (حد قفل Python نفسه) عدا `cross-spawn` 7.1.2 و `minimatch` 11.0.12
(متعديتان للتطوير، رُفعتا بـ `npm audit fix` لإغلاق ثغرة حرجة ومنخفضة؛ الأمن مقدَّم على العمر).
بلا مكتبة توجيه ولا UI kit ولا QR ولا خطوط CDN (خطوط النظام)، ولا تحليلات ولا اتصال خارجي.
