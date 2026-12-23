# `licensing` (C11، T-007)

الرخصة الموقعة Ed25519 دون اتصال، وحالاتها الأربع، والإنفاذ المتدرج، وأداة رخصة للتطوير.
المتطلبات: DS-12.R001، DS-12.R002، DS-12.R004 (واجهة المزود المزدوج: هنا مزود الرمز الموقع)، و ADR-001 كما عدّله CR-001.
**لا اتصال صادر:** التحقق محلي بالمفتاح العام المضمّن.

## الملفات
| الملف | ما فيه |
|---|---|
| `signing.py` | صيغة JWS المضغوطة (`EdDSA`)، والمفاتيح الموثوقة لكل بيئة، والتوقيع والتحقق |
| `claims.py` | المطالبات بعقد `license-claims` 1.0.0: الغلاف (`installation_id` و `environment` و `issued_at` و `valid_from`) والاستحقاق متداخلاً في `entitlement` (عقد `capability-entitlement` بـ `$ref`)، والربط بالتثبيت والبيئة |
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

كل مسار يغيّر حالة يمر بـ `authorize()` (Q-59، Q-80): الفاعل يحمل حالة الرخصة (`service.state_for(tenant_id)`)، وكل إجراء له فئة `Operation`. مستأجر غير مستأجر الرخصة ← `invalid`. البوابة والمهام تسأل `authorize()` بفاعل النظام (`Subject.for_system`). مهام الاحتفاظ المجدولة (`retention`) تمر في `expired` و `clock_rollback` (Q-71).
الدخول والجلسات وتغيير كلمة المرور لا تُحجب بالرخصة. الصياغة والمحركات وسير العمل فئة `task_start`.

## شكل الحمولة (`license-claims` 1.0.0، Q-135)
```json
{"installation_id": "...", "environment": "development", "issued_at": "...", "valid_from": "...",
 "entitlement": {"license_id": "...", "tenant_id": "...", "tier": "pilot", "valid_until": "...", "...": "..."}}
```
لا رخص إنتاجية صادرة بعد (Q-55)، فلا طبقة توافق مع الحمولة المسطحة السابقة: ترفض بـ `invalid_claims`. رخص التطوير القديمة تُعاد بأداة التطوير.

## التشغيل في التطوير
1. `python -m app.shared.migrate`، ثم `python -m app.identity.bootstrap ...` (يطبع معرّف المستأجر).
2. `python -m app.commercial.licensing info`: يطبع معرّف التثبيت.
3. `MANSATI_ENVIRONMENT=development python -m app.commercial.licensing.devtool --tenant-id <المستأجر> --installation-id <التثبيت> --valid-days 30 --out .local/dev.jwt`
4. ضع السطر المطبوع `MANSATI_LICENSE_DEV_PUBLIC_KEY=...` في البيئة (`LICENSE_DEV_PUBLIC_KEY` في `.env` لـ Compose).
5. `python -m app.commercial.licensing install .local/dev.jwt --tenant-id <المستأجر>`، ثم شغّل `api`.

**في Compose** لا يقلع `api` قبل الخطوة 5، فتُنفَّذ الخطوات بخدمة `bootstrap` قبل `docker compose up -d`. الأوامر بترتيبها في رأس `compose.yaml`.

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
- الإنفاذ على المسارات عبر `authorize()` (T-014-cont)؛ لا وسيط HTTP عام: المسار الجديد يعلن إجراءه في `ACTION_OPERATIONS`.
