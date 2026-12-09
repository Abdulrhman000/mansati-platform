## المهمة
T-003: CI بالخطوات lint، والأنواع، والاختبارات، و `pip-audit`، وفحص الصور، و SBOM، وتوقيع الصور، وفحص الادعاءات المطلقة، و `build.py --check`. القبول: A9، والفحص أخضر. ومعه الشرط الثاني من Q-04: قفل كل التبعيات بالبصمات.

> **`.github/` محمي:** الـ workflow الكامل في `ci/ci.proposed.yml`. على المالك نسخه كما هو إلى `.github/workflows/ci.yml` على فرع `owner/*`. اختبار آلي يثبت أن مهمة `deep-specs` الحالية فيه مطابقة حرفياً (بعد التحليل)، وكذلك المشغّلات والصلاحيات الافتراضية.

## معرّفات DS المتأثرة (إلزامي)
- DS-14.R003: بوابات الجودة الرقمية. lint، والأنواع، والاختبارات بحد تغطية 90%، والادعاءات المطلقة.
- DS-11.R012: صور حاويات موقعة (cosign keyless)، و SBOM، وفحص CVE.
- DS-12.R003: صور خالية من الثغرات (Trivy) شرطاً للإطلاق.
- DS-11.R008: فحص التبعيات (`pip-audit`) وقفلها بالبصمات.
- DS-11.R005 (جزئياً): SAST بقواعد `ruff` الأمنية (`S`، Bandit).
- DS-10.R008: المكدس، مقفلاً ومثبتاً.

## ما الذي تغيّر
- **قفل Q-04:**
  - `requirements.lock` (14 حزمة، للتشغيل) و `requirements-dev.lock` (55 حزمة، ومنها `uvicorn` و `PyYAML`). كل حزمة مباشرة ومتعدية بإصدار وبصمة sha256.
  - التوليد بـ `uv pip compile --universal --python-version 3.12 --generate-hashes --exclude-newer 2026-11-25`. الحل يشمل كل المنصات، ولا إصدار أحدث من أسبوعين.
- **`scripts/ci/lockfile.py`:**
  - `compile`: يولّد القفلين.
  - `verify`: فحص دون اتصال؛ كل تثبيت في pyproject موجود في القفل بالإصدار نفسه، وكل حزمة لها بصمة.
  - `drift`: يعيد التوليد ويقارن، فيفشل CI إن خرج القفل عن pyproject.
- **`docker/python.Dockerfile`:** يثبّت بـ `pip install --require-hashes --no-deps -r requirements.lock` فقط.
- **`scripts/ci/check_claims.py`:**
  - يفحص الملفات المتتبعة بـ git، عدا `docs/` و `.pr/` و `CLAUDE.md` لأنها تنقل النص الخام حرفياً.
  - السطر المقصود يُستثنى بـ `claims-check: allow`.
- **`ci/ci.proposed.yml`** + `ci/README.md`: خمس مهام:
  - `deep-specs`: كما هي.
  - `python`: القفل، و ruff، و mypy، و pytest، والادعاءات.
  - `dependency-audit`: pip-audit.
  - `images`: بناء وفحص Trivy و SBOM.
  - `sign`: على `main` فقط؛ دفع إلى GHCR، وتوقيع، وشهادة SBOM، وتحقق.
- **أدوات التطوير** في `pyproject.toml` (قسم `dev`، مقفلة): `ruff==0.17.6`، و `mypy==2.4.1`، و `pip-audit==2.10.1`، و `uv==0.13.10`.
- **إعداد ruff و mypy:**
  - ruff بالقواعد E و F و W و I و B و UP و S.
  - mypy بوضع `strict`.
  - إصلاح نوع `TELEMETRY_OFF` إلى `TelemetryConfig`.
  - التغطية تشمل `scripts/ci`.
- **صور الحاويات، لإغلاق A9 (تغيير على صور T-002):**

  | الخدمة | قبل | بعد | Trivy (عالية/حرجة) قبل → بعد |
  |---|---|---|---|
  | api و worker | `python:3.12.16-slim-trixie` | `python:3.12.16-alpine3.25` | 54 (47 بلا إصلاح) → 0 |
  | web | `nginx-unprivileged:1.31.7-alpine3.24` مباشرة | صورة مشتقة `docker/web.Dockerfile` + `apk upgrade` | 27 (منها 1 حرجة) → 0 |
  | postgres | `postgres:16.16-trixie` | صورة مشتقة `docker/postgres.Dockerfile`: alpine3.25، و `apk upgrade`، وحذف `gosu`، وتشغيل بالمستخدم `postgres` | 100 (منها 2 حرجة) → 0 |
  | opa | `opa:1.23.0-static` | بلا تغيير | 0 → 0 |

  - `gosu` ثنائي Go قديم مسؤول عن 26 ثغرة. لا حاجة إليه لأن الحاوية تبدأ بالمستخدم `postgres` مباشرة.
  - صفحة web وقالب nginx وسكربت المخططات صارت داخل الصور بدل ربطها بمجلدات.
- `tests/unit/`: اختبارات القفل، والادعاءات، والـ workflow، وأن كل Dockerfile ينتهي بمستخدم غير جذري.
- `05` §3: حالة T-002 (مدموج) و T-003.

## معايير القبول المتأثرة (A1–A17)
- **A9:** صفر ثغرات حرجة أو عالية في التبعيات والصور. محقق محلياً على هذا الفرع (أدناه).

## الاختبارات والفحوص المحلية (Windows، Python 3.13.17، Docker 29.9.3)
- [x] `pytest`: 99 ناجحاً، والتغطية 98.71% (الحد 90%).
- [x] `ruff check .` و `ruff format --check .`: نظيف.
- [x] `mypy`: `no issues found in 33 source files`.
- [x] `lockfile.py verify` و `lockfile.py drift`: نظيفان. `pip install --require-hashes -r requirements-dev.lock` ينجح.
- [x] `check_claims.py`: صفر.
- [x] `pip-audit` على القفلين: `No known vulnerabilities found`.
- [x] Trivy 0.76.2 بـ `--severity HIGH,CRITICAL --exit-code 1` **دون** `--ignore-unfixed`: الصور الأربع (python و web و postgres و opa) بخروج 0.
- [x] SBOM: CycloneDX 1.7 للصورة `python` (54 مكوناً).
- [x] تشغيل نظيف للمكدس بالصور الجديدة:
  - الخدمات الخمس `healthy`، و `/` و `/api/openapi.json` ← 200.
  - 23 مخططاً، و postgres بالمستخدم 70 بلا `gosu`.
- [x] `python docs/architecture/deep-specs/_build/build.py --check`: `sources=65 lines=2582 reqs=220 errors=0`.
- [ ] **لم يُشغَّل محلياً:** التوقيع (cosign keyless) لأنه يحتاج هوية OIDC من GitHub Actions، والـ workflow نفسه حتى ينسخه المالك. أول تشغيل على `main` هو التحقق.
- [x] اختبارات صلاحيات: لا نقاط API جديدة.

## الاتصال الخارجي والأسرار (CI فقط، لا كود المنتج)
- **`pip-audit`:** قاعدة ثغرات PyPI/OSV.
- **Trivy:** تنزيل قاعدة الثغرات (ghcr.io).
- **cosign keyless:** Fulcio و Rekor من Sigstore، بهوية OIDC للـ workflow. أي أن هوية التوقيع ومعرّف الصورة يُسجَّلان في سجل الشفافية العام Rekor.
- **GHCR:** دفع الصور بـ `GITHUB_TOKEN` المدمج.
- **لا سر في GitHub Secrets مطلوب.** الصلاحيات المرتفعة (`id-token: write` و `packages: write`) في مهمة `sign` وحدها، وعلى `main` وحده.

## التزام القواعد الصلبة (CLAUDE.md §3)
- [x] لا ميزة أو مكتبة وظيفية خارج النطاق. الأدوات المضافة أدوات تطوير وCI مسماة في T-003، مقفلة، ولا تدخل صورة التشغيل.
- [x] لا أرقام بلا إسناد، ولا ادعاءات مطلقة.
- [x] لا اتصال صادر جديد في المنتج، ولا أسرار.

## افتراضات وأسئلة
- **`[افتراض]` تغيير صور T-002 ضمن T-003:** لأن A9 شرط قبول هذه المهمة، ولم يكن ممكناً أن يكون الفحص أخضر بالصور السابقة. إن فُضّل فصله في PR مستقل فهو جاهز للفصل.
- **`[افتراض]` `apk upgrade` في صورتي web و postgres** يجعل البناء غير متطابق بايتياً بين تشغيلين. الفحص والـ SBOM والتوقيع على الصورة الناتجة نفسها، فما يُنشر هو ما فُحص.
- **`[افتراض]` تجاوز قاعدة "عمر أسبوعين" للصور:** `python:3.12.16-alpine3.25` و `postgres:16.16-alpine3.25` بُنيتا في 2026-12-08، والأمن هنا مقدَّم على العمر. القفل نفسه يحترم القاعدة (`--exclude-newer`).
- **`[افتراض]` بوابة pip-audit أشد من A9:** تفشل على أي ثغرة معروفة مهما كانت شدتها، لأن pip-audit لا يصنف الشدة. الاستثناء يكون بـ `--ignore-vuln` مع مبرر موثق في PR.
- **`[افتراض]` الإجراءات مثبتة بالوسوم** (`actions/checkout@v4` وغيرها) كما في `ci.yml` الحالي. يُقترح تثبيتها ببصمات الـ commit عند النسخ إلى `.github/`، وهذا قرار المالك.
- **ملاحظة:** اسم الخطوة الحالي "تغطية المواصفات العميقة 100% وربط السجل" نُقل حرفياً، مع تعليق `claims-check: allow` حتى لا يفشل فحص الادعاءات. يُقترح أن يعيد المالك تسميتها، إذ لا يمكنني تعديل `.github/`.
- **ملاحظة:** حزم GHCR الأولى تُنشأ خاصة بالمستودع. يلزم التحقق من إعدادات الحزمة بعد أول دفع.
- **التوثيق في `04-tech-stack-and-dependencies.md`** (الشرط الأول من Q-04) متروك لـ T-012 كما طُلب.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
