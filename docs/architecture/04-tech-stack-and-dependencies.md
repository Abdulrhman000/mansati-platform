# 04 — المكدس التقني والتبعيات (T-012)

> **المهمة:** T-012 (يراجعه الـ Consultant). **المتطلبات العميقة:** [DS-10.R008](deep-specs/DS-10-technical-kernel.md#ds-10r008) (المكدس)، و [DS-10.R009](deep-specs/DS-10-technical-kernel.md#ds-10r009) (العمل دون اتصال والنماذج المحلية)، و [DS-10.R028](deep-specs/DS-10-technical-kernel.md#ds-10r028) (المكدس الخوارزمي)، و [DS-11.R012](deep-specs/DS-11-cyber-compliance.md#ds-11r012) (سلسلة التوريد).
> **القرارات الحاكمة:** السجل [§5.3](00-scope-accountability-ledger.md)، و Q-01 و Q-04 و Q-15 و Q-29 و Q-41 و Q-79 و Q-86 و Q-105 و Q-106 و Q-170 في [`05-builder-handoff.md`](05-builder-handoff.md)، وطلب التغيير [CR-002](../change-requests/CR-002-pdf-msg-parsers.md).
> **الاختبار الحارس:** `tests/unit/test_tech_stack_doc.py` يفشل إن غابت عن هذه الوثيقة تبعية مباشرة في `pyproject.toml` أو `web/package.json`، أو خالف إصدارها هنا إصدار القفل، أو غابت صورة مثبتة بالبصمة من `docker/*.Dockerfile` أو `compose.yaml`.

## 0. مصدر كل رقم في هذه الوثيقة
لا إصدار ولا ترخيص هنا من الذاكرة. كل قيمة مأخوذة بأحد الأوامر التالية، شُغّلت في **2026-12-10** على `origin/main` عند `a4e43bc`:

| الرمز | المصدر | ما يعطيه |
|---|---|---|
| [L] | `requirements.lock` و `requirements-dev.lock` (آخر تعديل 2026-12-10، T-009a)، و `web/package-lock.json` (آخر تعديل 2026-12-10، T-011a) | الإصدار المقفول والبصمة |
| [M] | `importlib.metadata` في بيئة مبنية بـ `pip install --require-hashes -r requirements-dev.lock` (CPython 3.12.16): الحقل `License-Expression`، وإلا `License`، وإلا مصنّف `License ::` | ترخيص حزم Python، ووجود امتدادات أصلية (`.pyd`/`.so`) |
| [N] | `package-lock.json` الحقول `license` و `deprecated` و `hasInstallScript` و `os`/`cpu`، مطابقة لـ `node_modules/<pkg>/package.json` بعد `npm ci` | ترخيص حزم npm وحالتها |
| [A] | `pip-audit -r <lock> --require-hashes --disable-pip` (pip-audit 2.10.1)، و `npm audit` و `npm audit --omit=dev` | الثغرات المعروفة في تاريخ التشغيل |
| [R] | واجهة PyPI JSON (`/pypi/<pkg>/json`) و `npm view <pkg> time dist-tags.latest` | تاريخ رفع الإصدار المقفول، وأحدث إصدار منشور يوم الفحص (مؤشر الصيانة) |
| [D] | `docker buildx imagetools inspect <tag>` (البصمة والتسميات)، و `apk list -I` داخل الصور المبنية محلياً، و Trivy (`aquasec/trivy:0.76.2` بالبصمة نفسها في `ci/ci.proposed.yml`) بكل المستويات | بصمة الصورة، وحزم النظام وتراخيصها، وثغراتها |
| [C] | قراءة الكود: `grep` لعبارات `import` في `app/` و `scripts/` و `tests/` | الاستخدام والمكوّن |

ما تعذر التحقق منه موسوم **`[غير متحقق]`** في موضعه، ومجموع في §10.

**نتيجة التدقيق في التاريخ أعلاه [A]:** `pip-audit` على القفلين: لا ثغرة معروفة. `npm audit` (كل التبعيات، 351 حزمة) و `npm audit --omit=dev`: صفر ثغرات. فعمود "الثغرات" في الجداول أدناه يعني هذه النتيجة.

## 1. Python: تبعيات التشغيل المباشرة (تُشحن في صورة `mansati/python`)
القفل: `requirements.lock`، 37 حزمة مع المتعدية [L] (بعد `pypdf` و `olefile` في T-016-cont، ولا متعدية جديدة معهما). الامتداد الأصلي من ملفات الحزمة المثبتة [M]؛ كلها عجلات جاهزة، و `docker/python.Dockerfile` لا يثبّت أي حزمة نظام (`apk add` غير موجود فيه).

| الحزمة | الإصدار [L] | الترخيص (SPDX) [M] | الغرض والمكوّن [C] | القرار | الأمن: الثغرات [A]، الصيانة [R]، الكود الأصلي [M] | دون اتصال (DS-10.R009) |
|---|---|---|---|---|---|---|
| `fastapi` | `0.165.0` | MIT | إطار الـ API (C0؛ مسارات C1 و C10 و C11 و C9) | CLAUDE.md §2، DS-10.R008 | 0؛ رُفع 2026-11-18، الأحدث 0.166.0؛ Python خالص | نعم. يجلب `opentelemetry-api` متعدياً (§2) |
| `pydantic` | `2.14.4` | MIT | نماذج الطلبات والإعداد (C0، C1، C13) | CLAUDE.md §2 (مكدس FastAPI) | 0؛ رُفع 2026-11-19، هو الأحدث؛ النواة `pydantic-core` 2.50.5 امتداد Rust | نعم |
| `uvicorn` | `0.54.0` | BSD-3-Clause | خادم ASGI لخدمة `api` (C0، `compose.yaml`) | Q-04، DS-10.R008 | 0؛ رُفع 2026-09-25، الأحدث 0.56.0؛ Python خالص (بلا الإضافة `standard`) | نعم |
| `jsonschema` | `4.26.0` | MIT | التحقق من العقود بـ Draft 2020-12 (`app/shared/contracts.py`، T-004) | T-004، CLAUDE.md (تعريف المنجز: JSON Schema) | 0؛ رُفع 2026-01-07، هو الأحدث؛ Python خالص (`rpds-py` المتعدية Rust) | نعم: المخططات تُحمَّل من القرص لا من الشبكة |
| `rfc3339-validator` | `0.1.4` | MIT | فاحص صيغة `date-time` يستعمله `FORMAT_CHECKER` في jsonschema (T-004) | T-004 تحت Q-04 | 0؛ **آخر إصدار 2021-05-12** (لا نشاط منذ 5 سنوات)؛ Python خالص | نعم |
| `psycopg` | `3.3.9` | **LGPL-3.0-only** | مشغّل PostgreSQL (`app/shared/db.py`، C10، C13، C1، الهجرات) | CLAUDE.md §2، Q-04 | 0؛ رُفع 2026-11-12، الأحدث 3.3.10؛ Python خالص | نعم |
| `psycopg-binary` | `3.3.9` | **LGPL-3.0-only** | تنفيذ C لـ psycopg مع libpq مضمّنة | CLAUDE.md §2، Q-04 | 0؛ كالسابق؛ **أصلي:** العجلة تضم في الصورة libpq و OpenSSL 3 و Kerberos و OpenLDAP و Cyrus SASL و libgcc_s (مجلد `psycopg_binary.libs`) [D] | نعم |
| `argon2-cffi` | `25.1.0` | MIT | Argon2id لكلمات المرور (C1، `app/identity/passwords.py`) | `02` C1 (Argon2id)، Q-04 | 0؛ رُفع 2025-06-03، هو الأحدث؛ الربط `argon2-cffi-bindings` 26.2.0 امتداد C | نعم |
| `pyotp` | `2.12.1` | MIT | TOTP لـ MFA (C1، `app/identity/mfa.py`) | `02` C1 (TOTP)، DS-11.R010، Q-04 | 0؛ رُفع 2026-11-19، الأحدث 2.12.4؛ Python خالص | نعم |
| `cryptography` | `50.0.2` | Apache-2.0 OR BSD-3-Clause | Ed25519 للرخصة (C11)، والتشفير على مستوى الحقل (`app/shared/crypto.py`، T-021)، وشهادات SSO (C1) | Q-41، T-007، T-021 | 0؛ رُفع 2026-09-30، الأحدث 51.0.1؛ امتداد Rust مع OpenSSL مضمّنة | نعم |
| `joserfc` | `1.8.0` | BSD-3-Clause | JOSE/JWT لـ OIDC (C1، `app/identity/oidc.py`) | Q-41 | 0؛ رُفع 2026-11-03، هو الأحدث؛ Python خالص | المكتبة نفسها لا تتصل [C]. التطبيق يجلب اكتشاف المزود و JWKS عبر `urllib` إلى مُصدِر يعدّه المستأجر (Q-48): HTTPS، بلا تحويل؛ في البيئة المعزولة يكون المزود داخلياً |
| `signxml` | `5.3.1` | Apache-2.0 | توقيع XML-DSig والتحقق منه لـ SAML (C1، `app/identity/saml.py`) | Q-41، Q-50 | 0؛ رُفع 2026-11-22، الأحدث 5.4.0؛ Python خالص | نعم [C] |
| `lxml` | `6.1.3` | BSD-3-Clause | تحليل XML لـ SAML (C1) | Q-41، Q-50 | 0؛ رُفع 2026-09-02، الأحدث 6.2.1؛ امتداد C (libxml2 و libxslt داخل العجلة `[غير متحقق]` من بيانات الحزمة) | نعم |
| `tzdata` | `2026.6` | Apache-2.0 | قاعدة مناطق IANA لـ `zoneinfo` في الجدولة (C13، `app/audit/jobs/cron.py`، T-024) | Q-04، T-024 | 0؛ رُفع 2026-10-28، هو الأحدث؛ بيانات فقط | نعم: بيانات محلية في الحزمة |
| `PyYAML` | `6.0.3` | MIT | قراءة `config/model-routing.yaml` و `config/tiers/*.yaml` بـ `SafeLoader` (C9، C15) | Q-04، Q-79 | 0؛ رُفع 2025-09-25، الأحدث 6.0.4 (2026-11-20)؛ امتداد C (libyaml) | نعم |
| `pypdf` | `7.1.1` | BSD-3-Clause | عدد صفحات PDF وخصائص المستند في مستورد الملفات (C19، `app/integration/pdf.py`، T-016-cont) | **CR-002** (Q-170)، DS-07.R011 | 0؛ رُفع 2026-11-18، الأحدث 7.3.1 (2026-12-08، بعد حد القفل)؛ Python خالص. لا متعدية على Python 3.12 (`typing_extensions` لـ < 3.11 فقط). الإضافة `crypto` غير مطلوبة، لكن `cryptography` مثبتة أصلاً، فالمستورد لا يفك التشفير: PDF المشفر يُرفض قبل أي محاولة | نعم [C]: لا تنفيذ JavaScript ولا جلب موارد. `jbig2dec` (برنامج خارجي يستدعيه pypdf لفك صور JBIG2) معطّل في إعداد المستورد، ولا تُفك الصور أصلاً |
| `olefile` | `0.47` | BSD-2-Clause AND HPND (البيانات: `BSD` والمصنّف `BSD License` [M]؛ `LICENSE.txt`: BSD ببندين، ومعه ترخيص PIL الأصلي لـ OleFileIO، وهو إذن متساهل من نوع HPND) | قراءة حاوية CFB لرسائل Outlook MSG (C19، `app/integration/cfb.py` و `outlook.py`، T-016-cont) | **CR-002** (Q-170)، DS-07.R011 | 0؛ رُفع 2023-12-01، هو الأحدث؛ Python خالص، بلا تبعيات | نعم [C] |

## 2. Python: متعدية تستحق الذكر (من القفل، لا تبعيات مباشرة)
| الحزمة | الإصدار [L] | الترخيص [M] | لماذا تُذكر |
|---|---|---|---|
| `starlette` | `1.10.0` | BSD-3-Clause | أساس FastAPI؛ كل الطلبات تمر بها |
| `pydantic-core` | `2.50.5` | MIT | امتداد Rust أصلي |
| `opentelemetry-api` | `1.45.2` | Apache-2.0 | يجلبها FastAPI (`# via fastapi` في القفل). **الواجهة وحدها بلا SDK ولا مُصدِّر**، فلا ترسل شيئاً: التتبع بلا مزود مسجل لا يُنتج بيانات. لا يُثبَّت `opentelemetry-sdk` ولا مُصدِّر OTLP [L]. إن أُضيف مُصدِّر لاحقاً (DS-10.R008 يسمّي OpenTelemetry) فوجهته داخلية فقط (CLAUDE.md §3.6) |
| `cffi` | `2.1.1` | MIT-0 | امتداد C تحت `argon2-cffi-bindings` و `cryptography` |
| `rpds-py` | `2026.9.1` | `[غير متحقق]` (لم يُستخرج في هذا الفحص) | امتداد Rust تحت `referencing` (jsonschema) |

## 3. Python: تبعيات التطوير المباشرة (لا تُشحن في أي صورة)
القفل: `requirements-dev.lock` (التشغيل + التطوير) [L]. تُثبَّت في CI والبيئات المحلية فقط؛ `docker/python.Dockerfile` يثبّت `requirements.lock` وحده.

| الحزمة | الإصدار [L] | الترخيص (SPDX) [M] | الغرض والمكوّن | القرار | الأمن: الثغرات [A]، الصيانة [R]، الكود الأصلي [M] | دون اتصال |
|---|---|---|---|---|---|---|
| `pytest` | `9.2.0` | MIT | الاختبارات (C0، T-001) | DS-10.R008 (Pytest)، T-001 | 0؛ هو الأحدث (2026-10-27)؛ Python خالص | نعم |
| `pytest-cov` | `7.1.0` | MIT | حد التغطية 90% في `pyproject.toml` (C0، T-003) | T-003، CLAUDE.md (تعريف المنجز) | 0؛ هو الأحدث (2026-03-21)؛ `coverage` المتعدية فيها امتداد C | نعم |
| `httpx` | `0.28.1` | BSD-3-Clause | يحتاجه `fastapi.testclient.TestClient` في الاختبارات فقط | T-001 | 0؛ رُفع 2024-12-06، الأحدث 0.29.0 (2026-11-26)؛ Python خالص | نعم |
| `ruff` | `0.17.6` | MIT | lint والتنسيق (C0، T-003) | T-003 | 0؛ هو الأحدث (2026-11-19)؛ ثنائي Rust | نعم |
| `mypy` | `2.4.1` | MIT | فحص الأنواع الصارم (C0، T-003) | T-003 | 0؛ هو الأحدث (2026-10-28)؛ مُترجم بـ mypyc (`.pyd`) | نعم |
| `pip-audit` | `2.10.1` | Apache-2.0 | فحص ثغرات القفلين (A9، T-003) | T-003 | 0؛ هو الأحدث (2026-06-10)؛ Python خالص | **لا:** يحتاج قاعدة ثغرات PyPI/OSV عبر الشبكة. يعمل في CI فقط |
| `uv` | `0.13.10` | MIT OR Apache-2.0 | توليد القفلين بالبصمات (`scripts/ci/lockfile.py compile`، T-003) | T-003 | 0؛ رُفع 2026-11-24، الأحدث 0.13.13؛ ثنائي Rust | التوليد يحتاج فهرس PyPI (أو مرآة داخلية)؛ `verify` في `lockfile.py` لا يتصل |

## 4. الواجهة (npm)
`web/package-lock.json` (lockfileVersion 3، 350 حزمة مثبتة) [L]. الإعداد `web/.npmrc`: `save-exact=true`، و `ignore-scripts=true` (لا سكربتات تثبيت؛ الحزمة الوحيدة التي تعلن سكربتاً هي `fsevents`، اختيارية لـ macOS، ولا تعمل)، و `engine-strict=true`.

### 4.1 تشغيل (تُشحن مبنية داخل `dist/` في صورة `mansati/web`)
الحزم غير التطويرية في القفل ثلاث فقط: `react` و `react-dom` و `scheduler` 0.28.0 (MIT) [N].

| الحزمة | الإصدار [L] | الترخيص [N] | الغرض والمكوّن | القرار | الأمن: الثغرات [A]، الصيانة [R] | دون اتصال |
|---|---|---|---|---|---|---|
| `react` | `19.3.1` | MIT | الواجهة (C14) | CLAUDE.md §2، Q-106 | 0؛ هو الأحدث (2026-10-14) | نعم: لا خطوط CDN ولا تحليلات (`web/README.md`) |
| `react-dom` | `19.3.1` | MIT | العرض في المتصفح (C14) | CLAUDE.md §2، Q-106 | 0؛ هو الأحدث (2026-10-14) | نعم |

### 4.2 تطوير (مرحلة البناء والاختبار؛ لا تُشحن: مرحلة `build` في `docker/web.Dockerfile` لا تصل الصورة النهائية)
كلها مقبولة تحت Q-106 بنية تحتية للواجهة (C14، T-011). الكود الأصلي: `rolldown` (عبر `vite`، ربط `@rolldown/binding`) و `lightningcss` ثنائيات لكل منصة [N].

| الحزمة | الإصدار [L] | الترخيص [N] | الغرض | الأمن: الثغرات [A]، الصيانة [R] |
|---|---|---|---|---|
| `@eslint/js` | `9.39.5` | MIT | قواعد eslint الأساسية | 0؛ الأحدث 10.0.1 (الفرع 9 قديم، انظر `eslint`) |
| `@testing-library/dom` | `10.4.2` | MIT | اختبارات DOM | 0؛ هو الأحدث |
| `@testing-library/jest-dom` | `8.0.0` | MIT | مطابقات DOM لـ vitest | 0؛ هو الأحدث |
| `@testing-library/react` | `16.3.3` | MIT | اختبارات المكونات | 0؛ هو الأحدث |
| `@testing-library/user-event` | `14.6.13` | MIT | محاكاة تفاعل المستخدم | 0؛ الأحدث 14.6.14 |
| `@types/react` | `19.3.1` | MIT | أنواع TypeScript | 0؛ الأحدث 19.3.3 |
| `@types/react-dom` | `19.3.0` | MIT | أنواع TypeScript | 0؛ هو الأحدث |
| `@vitejs/plugin-react` | `6.3.0` | MIT | JSX في Vite | 0؛ الأحدث 6.3.1 |
| `@vitest/coverage-v8` | `5.1.1` | MIT | تغطية الاختبارات (حد 90%) | 0؛ الأحدث 5.1.2 |
| `axe-core` | `4.14.1` | **MPL-2.0** | فحص الوصولية في الاختبارات | 0؛ هو الأحدث؛ لا يُشحن (Q-106) |
| `eslint` | `9.39.5` | MIT | lint | 0؛ **موسوم `deprecated` في السجل**: "This version is no longer supported" [N]؛ الأحدث 10.16.0 |
| `eslint-plugin-jsx-a11y` | `6.10.2` | MIT | قواعد الوصولية | 0؛ هو الأحدث، لكن **آخر إصدار 2024-10-26** |
| `eslint-plugin-react-hooks` | `7.1.1` | MIT | قواعد الخطافات | 0؛ هو الأحدث |
| `globals` | `17.14.0` | MIT | متغيرات البيئة العامة لـ eslint | 0؛ الأحدث 17.15.0 |
| `jsdom` | `31.0.1` | MIT | DOM للاختبارات | 0؛ هو الأحدث |
| `typescript` | `6.0.3` | Apache-2.0 | المترجم وفحص الأنواع | 0؛ الأحدث 7.0.2 |
| `typescript-eslint` | `8.74.0` | MIT | lint لـ TypeScript | 0؛ الأحدث 8.75.0 |
| `vite` | `8.3.8` | MIT | البناء وخادم التطوير | 0؛ الأحدث 8.4.2؛ أصلي عبر `rolldown` 1.2.19 و `lightningcss` 1.33.0 |
| `vitest` | `5.1.1` | MIT | مشغّل الاختبارات | 0؛ الأحدث 5.1.2 |

**دون اتصال:** لا شيء من أعلاه يتصل وقت التشغيل لأنه لا يُشحن. البناء نفسه (`npm ci`) يحتاج سجل npm أو مرآة داخلية؛ و `npm audit` يحتاج قاعدة ثغرات السجل (CI فقط، `ci/web-ci.proposed.yml`). في مرحلة البناء: `NPM_CONFIG_UPDATE_NOTIFIER=false` و `NPM_CONFIG_AUDIT=false` و `NPM_CONFIG_FUND=false` (`docker/web.Dockerfile`).

## 5. الصور الأساسية وصور الخدمات
البصمة في الجدول هي المكتوبة في الملف، وطابقت `docker buildx imagetools inspect <tag>` في 2026-12-10 لكل الصور الست [D]. حزم النظام ونتائج Trivy من صور مبنية محلياً بالملفات الحالية (`mansati/python:dev` بُنيت 2026-12-09) [D].

| الصورة | الإصدار | الترخيص | الاستخدام والمكوّن | القرار | الأمن [D] | دون اتصال |
|---|---|---|---|---|---|---|
| `python:3.12.16-alpine3.25@sha256:5d6f524024bca435ef0e1202bdc601fa883718491fc0a53bd139d08aeef2d419` | `3.12.16` | Python-2.0 (PSF) `[غير متحقق]`: الصورة بلا تسمية ترخيص | أساس `mansati/python` (خدمات `api` و `worker` و `migrate` و `bootstrap`؛ C0) | CLAUDE.md §2 (Python 3.12)؛ استثناء العمر في `ci/README.md` | Trivy على `mansati/python:dev`: 0 عالية أو حرجة؛ **6 في `pip` 25.0.1** المضمّن في الصورة الأساسية (5 متوسطة، 1 منخفضة: CVE-2025-8869، CVE-2026-1703، CVE-2026-3219، CVE-2026-6357، CVE-2026-8643، CVE-2026-13346)؛ يؤكدها `pip-audit` على `pip==25.0.1`. انظر §11 | نعم. `PIP_DISABLE_PIP_VERSION_CHECK=1` في `docker/python.Dockerfile` |
| `postgres:16.16-alpine3.25@sha256:8b1bbf3ac5d470303d7527c747efb286ceda32b3eded14a0af0f5be860c1f8c6` | `16.16` | PostgreSQL `[غير متحقق]`: الصورة بلا تسمية ترخيص | قاعدة البيانات (C0؛ C10، C13، C1) | CLAUDE.md §2 (PostgreSQL 16)؛ استثناء العمر في `ci/README.md` | Trivy على `mansati/postgres:dev`: 0 بكل المستويات. `gosu` محذوف في الملف | نعم |
| `node:24.24.0-alpine3.25@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4` | `24.24.0` | MIT `[غير متحقق]`: الصورة بلا تسمية ترخيص | مرحلة البناء في `docker/web.Dockerfile` فقط؛ **لا تُشحن** | T-011، Q-106 | لا تصل الصورة النهائية | تحتاج السجل أثناء `npm ci` فقط |
| `nginxinc/nginx-unprivileged:1.31.7-alpine3.24@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e` | `1.31.7` | تسمية الصورة `Apache-2.0` (لمستودع ملفات Docker)؛ nginx نفسه BSD-2-Clause `[غير متحقق]` | خادم `web` (C14) ووكيل `/api/` | T-011، Q-18 | Trivy على `mansati/web:dev` (بعد `apk upgrade`): 0 بكل المستويات | نعم |
| `openpolicyagent/opa:1.23.3-static@sha256:897ef5d4b6620fdefbf24cc2bcb82d1fddc66d0f89235f4ca723710b722323a2` | `1.23.3` (`opa version`: Go 1.27.5؛ Q-287) | Apache-2.0 `[غير متحقق]`: التسميات لصورة Chainguard `static` | نقطة القرار (C21)؛ السياسات منذ T-018a: حزمة `app/policy/rego` يرفعها `api` و `worker` بعد التحقق من بصمتها | السجل §5.3 A-08، Q-01 | Trivy: 0 عالية أو حرجة؛ 8 بمستوى `UNKNOWN` (بلا تصنيف خطورة في قاعدة Trivy) | نعم: `--skip-version-check` في `compose.yaml` يمنع فحص الإصدار مقابل GitHub؛ لا سجلات قرارات ولا حزم سياسات بعيدة مُعدّة |
| `vllm/vllm-openai:v0.34.0@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1` | `0.34.0` (CUDA 13.0.2، أساس Ubuntu) | vLLM Apache-2.0 (تعليق `compose.yaml`)؛ **أساس NVIDIA CUDA بترخيص NVIDIA الخاص** `[غير متحقق]` | نموذج محلي اختياري، ملف تعريف `local-model` (C9، A7، G2) | Q-86، Q-103 | **`[غير متحقق]`:** لم تُسحب الصورة؛ و CI لا يفحصها لأن `docker compose config --images` يُسقط الخدمات ذات ملف التعريف (جُرّب محلياً) | انظر §6 |

## 6. ما قد يتصل بالخارج، وكيف أُغلق (CLAUDE.md §3.6، DS-10.R009)
| المكوّن | الاتصال المحتمل | كيف يُمنع | المصدر |
|---|---|---|---|
| vLLM | إحصاءات استخدام إلى خادم vLLM؛ تنزيل الأوزان والمُرمِّزات من Hugging Face | `VLLM_NO_USAGE_STATS=1` و `DO_NOT_TRACK=1` و `HF_HUB_OFFLINE=1` و `TRANSFORMERS_OFFLINE=1`؛ الأوزان مركّبة للقراءة من `LOCAL_MODEL_DIR`؛ والخدمة على شبكة `backend` الداخلية (`internal: true`) بلا خروج | `compose.yaml` |
| OPA | فحص الإصدار مقابل GitHub عند الإقلاع | `--skip-version-check`، وشبكة `backend` الداخلية | `compose.yaml` |
| pip داخل صورة python | فحص إصدار pip | `PIP_DISABLE_PIP_VERSION_CHECK=1`، و `PIP_NO_CACHE_DIR=1` | `docker/python.Dockerfile` |
| npm في مرحلة البناء | منبّه التحديث، و audit، و fund | `NPM_CONFIG_UPDATE_NOTIFIER=false` و `NPM_CONFIG_AUDIT=false` و `NPM_CONFIG_FUND=false`، و `fund=false` في `web/.npmrc` | `docker/web.Dockerfile` |
| OIDC (التطبيق، لا مكتبة) | اكتشاف المزود و JWKS | وجهة يعدّها المستأجر، HTTPS بلا تحويل (Q-48)؛ قائمة سماح على مستوى النشر مع T-023 | `app/identity/oidc.py` |
| بوابة النماذج (التطبيق) | المحولات المعدّة فقط | `urllib` من المكتبة القياسية، بلا SDK، ويهمل `HTTP_PROXY` (`app/model_gateway/transport.py`)؛ `hosted_public` ممنوع قبل T-025 (Q-84) | `config/model-routing.yaml` |
| `opentelemetry-api` | لا شيء بلا SDK ومُصدِّر | غير مثبتين | `requirements.lock` |
| أدوات CI (`pip-audit`، `npm audit`، `uv compile`، Trivy) | قواعد الثغرات والفهارس | تعمل في CI فقط، لا في صورة مشحونة | `ci/ci.proposed.yml` |

**البناء في بيئة معزولة:** الصور المشحونة لا تحتاج اتصالاً وقت التشغيل. أما **البناء** فيحتاج فهرس PyPI وسجل npm وسجل الصور، أو مرايا داخلية لها. البصمات في القفلين وفي `package-lock.json` وفي `FROM` تجعل المرآة قابلة للتحقق.

## 7. مكتبات §5.3 المعتمدة لـ V1.0 ولم تُستعمل بعد
لم تُضف إلى أي قفل. الإصدار "المخطط" هو ما يحله `uv pip compile --universal --python-version 3.12 --exclude-newer 2026-11-25T00:00:00Z` (حد القفل الحالي) في 2026-12-10، والترخيص من PyPI JSON لذلك الإصدار [R]. **ليس قراراً:** يُعاد الحل والمراجعة عند إدخال كل مكتبة في مهمتها.

| المكتبة | الإصدار المخطط | الترخيص [R] | المكوّن والمهمة | بند السجل | ملاحظات للمراجعة عند الإدخال |
|---|---|---|---|---|---|
| OPA (صورة الخادم) | مستعمل في `compose.yaml` (§5) | Apache-2.0 | C21، السياسات منذ T-018a | A-08 | لا مكتبة Python؛ الاستدعاء HTTP داخلي بالمكتبة القياسية (`app/policy/opa.py`) |
| `ortools` | `9.15.6755` | Apache-2.0 | C17 (CP-SAT: المسار الحرج والجدولة) | A-02 | يجلب `numpy` و `pandas` و `protobuf` و `absl-py`؛ ثنائيات أصلية |
| `statsmodels` | `0.15.0` | BSD-3-Clause | C17 (التنبؤ) | A-03 | يجلب `scipy` و `pandas` و `patsy` و `formulaic`؛ لا تُستعمل دوال جلب البيانات من الشبكة (مثل `get_rdataset`) |
| `ruptures` | `1.1.10` | BSD-2-Clause | C17 (نقاط التغير) | A-03 | يجلب `numpy` و `scipy` |
| `pymcdm` | `1.4.0` | MIT | C17، C25 (TOPSIS، AHP، PROMETHEE) | A-04 | **يجلب `matplotlib` 3.11.2 (رخصة PSF) وتبعياته** حتى لو لم يُرسم شيء؛ يستحق قياس الحجم |
| `scipy` | `1.18.1` | BSD-3-Clause (مصنّف BSD) | C17 | A-04 | ثنائيات أصلية (BLAS/LAPACK) |
| `networkx` | `3.7` | BSD-3-Clause | C17 (سلسلة القيمة والترابط) | A-05 | Python خالص، بلا تبعيات إلزامية |
| `duckdb` | — | MIT | C35، C17 | A-07 | **مؤجل (Q-281):** لا عجلة musl في أي إصدار، فيُبنى من المصدر في صورة Alpine (شرط A9) ويفشل بلا مترجم. فهرس الأدلة (T-106) بتعابير Polars وحدها؛ يعود إن نُشرت عجلة musl أو قُرر بناؤه في مرحلة بناء منفصلة |
| `polars` | `2.2.0` | MIT | C35، C17 | A-07 | يجلب `polars-runtime-32` (ثنائي Rust) |
| `transitions` | `0.9.3` | MIT | C13/C17 (وسيط SLA) | A-09 | يجلب `six` (موجود في القفل) |
| `python-bidi` | `0.6.12` | **LGPL** (مصنّف PyPI، بلا SPDX دقيق) | C7 (منقّي BiDi) | A-12 | copyleft؛ انظر §8 |
| `regex` | `2026.11.23` | Apache-2.0 AND CNRI-Python | C7 | A-12 | امتداد C |

خارج V1.0 أو بطلب تغيير (للعلم، لا يُخطط لها هنا): Prophet و rustworkx بطلب تغيير، و SimPy و PM4Py في V1.2 (Q-01).

## 8. ملاءمة التراخيص (copyleft)
لا حكم قانونياً هنا؛ هذه قائمة للمالك. "يُشحن" = داخل صورة يوزعها المنتج.

| البند | الترخيص | يُشحن؟ | الملاحظة |
|---|---|---|---|
| `psycopg` و `psycopg-binary` 3.3.9 | LGPL-3.0-only [M] | **نعم** (`mansati/python`) | استعمال غير معدّل بالاستيراد الديناميكي. التزامات LGPL (نص الرخصة، وإمكان استبدال المكتبة) قائمة عند التوزيع على المستأجر. **بند للمالك** |
| حزم النظام في Alpine داخل `mansati/python` و `mansati/postgres` و `mansati/web` | GPL-2.0-only: `busybox`، `apk-tools`، `libapk`، `alpine-baselayout`، `scanelf`، `ssl_client`؛ GPL-3.0-or-later: `readline`، `gdbm`، و `bash` (postgres فقط)، و `gettext-envsubst` (web)؛ LGPL: `libintl`، `libnsl`، `geoip` (web)، و `libgcc`/`libstdc++` (GPL مع استثناء وقت التشغيل) [D] | **نعم** | برامج مستقلة غير معدّلة داخل الصورة. توزيع الصورة لجهة خارجية يستتبع توفير المصدر المقابل أو عرضاً مكتوباً به وفق GPL. **بند للمالك** |
| `ca-certificates` | MPL-2.0 AND MIT [D] | نعم | بيانات شهادات غير معدّلة |
| `axe-core` 4.14.1 | MPL-2.0 [N] | لا (تطوير) | Q-106 |
| `lightningcss` 1.33.0 وثنائياته | MPL-2.0 [N] | لا (متعدية لـ `vite`، مرحلة البناء) | ما يُخرجه (CSS مصغّر) في `dist/` من كودنا |
| صورة vLLM | Apache-2.0 + Ubuntu (GPL/LGPL) + **NVIDIA CUDA (ترخيص خاص)** `[غير متحقق]` | لا يبنيها المنتج؛ يسحبها المشغّل من Docker Hub | إن وُزّعت ضمن حزمة معزولة فشروط CUDA تحتاج مراجعة. **بند للمالك** |
| `python-bidi` (مخطط) | LGPL [R] | سيُشحن عند إدخاله | يُراجع في مهمته (C7) |

بقية التراخيص في القفلين وحزم npm: MIT، و BSD، و Apache-2.0، و ISC، و MIT-0، و BlueOak-1.0.0، و 0BSD، و CC0-1.0، و Python-2.0 (`argparse` في npm، تطوير)، و CC-BY-4.0 (`caniuse-lite`، بيانات، تطوير) [M][N].

## 9. سياسة الترقية
1. **القفل بالبصمات:** Python بـ `uv pip compile --universal --generate-hashes` (`scripts/ci/lockfile.py compile`)، والتثبيت في الصورة وفي CI بـ `pip install --require-hashes`. CI يشغّل `lockfile.py verify` (دون اتصال) و `drift` (يعيد الحل ويقارن). npm بـ `npm ci` من `package-lock.json` (بصمات `integrity`)، بإصدارات دقيقة (`save-exact`) وبلا سكربتات تثبيت.
2. **حد العمر:** لا إصدار أحدث من `EXCLUDE_NEWER = "2026-11-25T00:00:00Z"` في `scripts/ci/lockfile.py`، والقفل npm محلول بـ `--before=2026-11-25` (`web/README.md`). يُرفع الحد عمداً في PR يحدّث القفل، لا آلياً.
3. **استثناءات الأمن (Q-105):** الأمن مقدَّم على العمر. كل استثناء يُوثق في `ci/README.md` بالحزمة والثغرة والقرار. القائمة الحالية: `cross-spawn` 7.1.2 (GHSA-ghv9-86vm-4v8m، حرجة) و `minimatch` 11.0.12 (GHSA-3924-r96c-gp9w، منخفضة)، متعديتان للتطوير؛ والصورتان `python:3.12.16-alpine3.25` و `postgres:16.16-alpine3.25` (بُنيتا 2026-12-08 [D]، مراجعة 2026-12-22).
4. **الصور:** بالإصدار والبصمة معاً. `apk upgrade` في صورتي web و postgres يغلق الثغرات المُصلحة؛ والتوقيع على البصمة الممسوحة نفسها (`ci/README.md`).
5. **البوابة:** صفر ثغرات عالية أو حرجة (A9) في `pip-audit` و `npm audit` و Trivy قبل الدمج.
6. **مكتبة جديدة:** بنية تحتية للمكدس المعتمد تُضاف بتحديث هذه الوثيقة والقفل معاً (الاختبار الحارس يفرض الأول)؛ وظيفية خارج §5.3 بطلب تغيير (Q-04، CLAUDE.md §3.9).

## 10. ما لم يُتحقق منه
- تراخيص الصور الأساسية `python` و `postgres` و `node` و `openpolicyagent/opa`: لا تسمية ترخيص في الصورة؛ القيم المذكورة من المشاريع الأصلية.
- صورة vLLM: محتواها، وتراخيص حزمها، وثغراتها؛ لم تُسحب، ولا يفحصها CI.
- ترخيص `rpds-py` (متعدية).
- المكتبات المربوطة داخل عجلة `lxml`، وتراخيص المكتبات داخل `psycopg_binary.libs` (الأسماء متحقق منها في الصورة، والتراخيص لا).
- ضبط DuckDB للعمل دون اتصال (مخطط، §7).
- "الصيانة" هنا مؤشر واحد: تاريخ الإصدار وأحدث إصدار منشور [R]؛ لا تقييم لنشاط المستودع أو لعدد المشرفين.

## 11. ملاحظات أمنية تحتاج قراراً
- **`pip` 25.0.1 في صورة التشغيل:** يأتي من الصورة الأساسية لا من القفل، فلا يراه `pip-audit`. Trivy يرصد 6 ثغرات متوسطة ومنخفضة، فلا يكسر بوابة A9 (عالية وحرجة فقط). الصورة لا تحتاج pip بعد التثبيت. الخيار (حذفه أو ترقيته في `docker/python.Dockerfile`) خارج نطاق T-012؛ سؤال في وصف الـ PR.
- **صورة vLLM خارج فحص CI:** ملف التعريف `local-model` يُسقطها من `docker compose config --images`. سؤال في وصف الـ PR.
- **صورة OPA:** Trivy يرصد 8 ثغرات بلا تصنيف خطورة (`UNKNOWN`)، فلا تكسر بوابة A9 ولا تُرى فيها. تحتاج قراءة يدوية قبل G8.
- **`eslint` 9 منتهي الدعم** و **`eslint-plugin-jsx-a11y` و `rfc3339-validator` بلا إصدار منذ زمن طويل:** لا ثغرة معروفة اليوم [A]؛ تُراقب.

## 12. الامتثال لـ Q-04: بنية تحتية أم وظيفية؟
القاعدة (Q-04): مكتبة البنية التحتية اللازمة لتشغيل المكدس المعتمد تُعتمد هنا؛ المكتبة التي تضيف قدرة وظيفية (محرك، أو تحليل، أو تكامل) خارج §5.3 تحتاج طلب تغيير.

| الفئة | المكتبات | التصنيف |
|---|---|---|
| مكدس الويب و API | `fastapi`، `starlette`، `pydantic`، `uvicorn` | بنية تحتية (DS-10.R008) |
| محللات الملفات غير الموثوقة (C19) | `pypdf`، `olefile` | **وظيفية: بطلب التغيير CR-002** المعتمد من المالك 2026-12-10 (Q-170)، لا تحت Q-04. البديل `extract-msg` مرفوض (GPL-3.0، §8) |
| قاعدة البيانات | `psycopg`، `psycopg-binary` | بنية تحتية |
| العقود والإعداد | `jsonschema`، `rfc3339-validator`، `PyYAML`، `tzdata` | بنية تحتية (T-004، Q-79، T-024) |
| بروتوكولات الأمن لمكوّن معتمد (C1، C11، T-021) | `argon2-cffi`، `pyotp`، `cryptography`، `joserfc`، `signxml`، `lxml` | بنية تحتية (Q-41) |
| أدوات التطوير و CI | `pytest`، `pytest-cov`، `httpx`، `ruff`، `mypy`، `pip-audit`، `uv`، وكل تبعيات npm التطويرية | بنية تحتية لا تُشحن (T-003، Q-106) |
| الواجهة | `react`، `react-dom` | بنية تحتية (CLAUDE.md §2، Q-106) |
| الصور | python، postgres، node، nginx، OPA، vLLM | بنية تحتية؛ OPA من §5.3 (A-08)، و vLLM بـ Q-86 |

**النتيجة:** المكتبتان الوظيفيتان الوحيدتان خارج §5.3 (`pypdf` و `olefile`) دخلتا بطلب التغيير CR-002 (T-016-cont)؛ لم تُرصد غيرهما. الحالة الحدّية الوحيدة: **vLLM** خادم نماذج اختياري دخل بقرار Q-86 لا من §5.3؛ التصنيف (بنية تحتية) للمعماري.

**Q-15 (`psycopg_pool`):** قُيّم ولم يُضف. الاتصال لكل طلب يكفي حتى قياس الحمل (AS-4)؛ إضافته حينها بنية تحتية تحت Q-04 وتمر بهذه الوثيقة.
**AS-2 (httpx لبوابة النماذج):** لم يتحقق؛ البوابة تستعمل `urllib` من المكتبة القياسية (`app/model_gateway/transport.py`)، و `httpx` تبعية اختبار فقط.
