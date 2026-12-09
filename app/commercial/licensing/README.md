# `licensing` (C11، T-007)

الرخصة الموقعة Ed25519 دون اتصال، وحالاتها الأربع، والإنفاذ المتدرج، وأداة رخصة للتطوير.
المتطلبات: DS-12.R001، DS-12.R002، DS-12.R004 (واجهة المزود المزدوج: هنا مزود الرمز الموقع)، و ADR-001 كما عدّله CR-001.
**لا اتصال صادر:** التحقق محلي بالمفتاح العام المضمّن.

## الملفات
| الملف | ما فيه |
|---|---|
| `signing.py` | صيغة JWS المضغوطة (`EdDSA`)، والمفاتيح الموثوقة لكل بيئة، والتوقيع والتحقق |
| `claims.py` | المطالبات: الاستحقاق بعقد `capability-entitlement`، والغلاف (`installation_id` و `environment` و `issued_at` و `valid_from`)، والربط بالتثبيت والبيئة |
| `state.py` | الحالات، وجدول الإنفاذ `ENFORCEMENT`، والإعدادات من `config/defaults.toml` (`licensing.*`) |
| `service.py` | `LicenseService`: الإقلاع، والقرار بذاكرة مؤقتة لثوانٍ، ومنع إرجاع الساعة، والتثبيت والتجديد، والتدقيق |
| `routes.py` | `GET /admin/license` و `PUT /admin/license` خلف `license.manage` |
| `__main__.py` | `python -m app.commercial.licensing info` و `install <ملف> --tenant-id <معرّف>` |
| `devtool.py` | أداة رخصة التطوير لمرة واحدة |
| `migrations/0011` | `commercial.installation` (معرّف التثبيت، و `last_seen_at` المتقدم وحده، وآخر حالة) و `commercial.licenses` (إلحاق) |

الواجهة لغير هذا السياق: `app/commercial/api.py`.

## الحالات والإنفاذ
| الحالة | المسموح |
|---|---|
| `active` | كل العمليات |
| `grace` | كل العمليات، مع `warning` في الحالة |
| `expired` | `read` و `audit` و `export` و `license_renew` |
| `clock_rollback` | مثل `expired` حتى تُصحَّح الساعة |
| `invalid` | `license_renew` فقط؛ وعند الإقلاع لا إقلاع |

المستهلك يسأل `service.check(Operation.X, tenant_id)` أو `require(...)`. مستأجر غير مستأجر الرخصة ← رفض.
الدخول والجلسات لا تُحجب بالرخصة. الصياغة والمحركات وسير العمل فئة `task_start`.

## التشغيل في التطوير
1. `python -m app.shared.migrate`، ثم `python -m app.identity.bootstrap ...` (يطبع معرّف المستأجر).
2. `python -m app.commercial.licensing info`: يطبع معرّف التثبيت.
3. `MANSATI_ENVIRONMENT=development python -m app.commercial.licensing.devtool --tenant-id <المستأجر> --installation-id <التثبيت> --valid-days 30 --out .local/dev.jwt`
4. ضع السطر المطبوع `MANSATI_LICENSE_DEV_PUBLIC_KEY=...` في البيئة (`LICENSE_DEV_PUBLIC_KEY` في `.env` لـ Compose).
5. `python -m app.commercial.licensing install .local/dev.jwt --tenant-id <المستأجر>`، ثم شغّل `api`.

أداة التطوير لا تحفظ المفتاح الخاص، وترفض العمل خارج `development` و `test`، ورخصتها موسومة `development` فيرفضها الإنتاج ولو بمفتاح موثوق.

## الإنتاج
- المفتاح العام الإنتاجي يُشحن في `config/licensing/production_public_key.pem` (PEM، Ed25519). **غير موجود بعد:** يضعه المالك. غيابه في `production` ← لا إقلاع.
- `MANSATI_LICENSE_DEV_PUBLIC_KEY` مرفوض في `production` (لا يُتجاهل).
- أداة إصدار الرخص الإنتاجية لدى المالك، خارج المنتج (ADR-001 §5).

## التدقيق (audit-event 1.4.0)
- `license.validated`: تثبيت ناجح (`details.event = "installed"`) أو مرفوض (`outcome = failure` و `details.reason`)، والعودة إلى `active`.
- `license.expired`: الانتقال إلى `grace` ثم إلى `expired`.
- `license.clock_rollback`: اكتشاف إرجاع الساعة، مع `last_seen_at` و `observed_at`.
- كل انتقال يُكتب مرة واحدة للتثبيت (`last_state`)، في سلسلة مستأجر الرخصة. رخصة غير مقروءة ← سجل التطبيق فقط.

## حدود معروفة
- `last_seen_at` يحميه trigger من دور التطبيق، لا من superuser القاعدة (مثل Q-07).
- مصدر SaaS (استحقاق Marketplace عبر C28) والتبديل بين المصدرين: مع T-301.
- لا وسيط إنفاذ على المسارات القائمة بعد: `capability` (T-014) و `jobs` (T-008) و `authorize` يستهلكون `check()`.
