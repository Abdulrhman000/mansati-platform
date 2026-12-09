## المهمة
T-002: Docker Compose (`api`، `worker`، `web`، `postgres`، `opa`) و `.env.example`. القبول: تشغيل نظيف.

## معرّفات DS المتأثرة (إلزامي)
- DS-10.R008: المكدس بالإضافة التدريجية. Docker و PostgreSQL 16 و OPA، وطابور على PostgreSQL بلا Broker ولا Redis ولا Temporal.
- DS-10.R009: لا اتصال صادر وقت التشغيل. شبكة `backend` داخلية بلا خروج، و OPA بـ `--skip-version-check`.
- DS-11.R009: التشغيل المعزول بحاويات محلية، ومخطط قاعدة بيانات لكل سياق.
- DS-11.R014: تقسيم الشبكة ومنع الوصول المباشر لقواعد البيانات. لا منفذ منشور لـ postgres أو opa أو api.
- DS-12.R003 (جزئياً): الأسرار لا في الملفات؛ `.env.example` بقيم وهمية، و `.env` مستثنى من git ومن سياق البناء.
- DS-01.R010: كل رقم (منافذ ومدد) متغير موثق في `.env.example`، لا قيمة مخفية في `compose.yaml` أو الكود.

## ما الذي تغيّر
- `compose.yaml`:
  - الخدمات الخمس، كل صورة سجل مثبتة بالإصدار والبصمة (digest):
    - `postgres:16.16-trixie`
    - `openpolicyagent/opa:1.23.0-static`
    - `nginxinc/nginx-unprivileged:1.31.7-alpine3.24`
  - `api` و `worker` من صورة واحدة تُبنى محلياً.
  - healthcheck لكل خدمة، و `depends_on` بشرط السلامة.
  - تصلب: `no-new-privileges` للكل؛ `cap_drop: ALL` و `read_only` حيث أمكن.
  - `postgres` بلا مصادقة `trust`: scram-sha-256 محلياً وعبر الشبكة.
- الشبكات:
  - `backend`: `internal: true`، تضم api و worker و postgres و opa.
  - `edge`: لـ web وحده، منشور على `127.0.0.1` ويمرر `/api/` إلى api.
- `docker/python.Dockerfile`:
  - `python:3.12.16-slim-trixie` مثبتة بالبصمة، ومستخدم غير جذري.
  - الإصدارات تُقرأ من `pyproject.toml` (مصدر واحد).
- `docker/postgres/initdb/01-context-schemas.sql`:
  - مُولَّد من `app/shared/db_schemas.py`: 23 مخططاً، واحد لكل سياق.
  - اختبار يمنع انحرافه عن `discover_contexts()`.
- `docker/web/default.conf.template` + `web/public/index.html`: صفحة مؤقتة RTL عربية؛ الواجهة الفعلية في T-011.
- `app/worker.py`:
  - هيكل العامل: نبض حياة في ملف، و `--check` لفحص الصحة.
  - المدد من متغيرات بيئة إلزامية. الطابور والجدولة في T-008.
- `pyproject.toml`: `uvicorn==0.54.0` (تشغيل api)، و `PyYAML==6.0.3` (للاختبارات فقط).
- `.env.example` و `.dockerignore`، و `05` §3: حالة T-001 (مدموج) و T-002.

## معايير القبول المتأثرة (A1–A17)
- A7 (تمهيد): الخدمات الخلفية بلا خروج شبكي. اختُبر فعلياً: `socket.create_connection(('1.1.1.1', 443))` من `api` ← `Network is unreachable`.
- A6 (تمهيد): مخطط لكل سياق.

## الاختبارات
- [x] `pytest`: 54 ناجحاً، والتغطية 100% من `app/`. منها 21 اختبار بنية لـ `compose.yaml` تعمل بلا Docker:
  - الخدمات الخمس، والتثبيت بالبصمة، و healthcheck.
  - النشر على loopback فقط، والشبكة الداخلية، والتصلب.
  - لا أسرار حرفية، وكل متغير موثق في `.env.example`.
  - مزامنة SQL المخططات.
- [x] **تشغيل نظيف فعلي** (Docker 29.9.3، Compose v5.7.0)، والخدمات الخمس `healthy`:
  ```
  cp .env.example .env
  docker compose up -d --build --wait
  ```
  - `GET /` و `/healthz` و `/api/openapi.json` عبر web ← 200.
  - 23 مخططاً في PostgreSQL.
  - `psql` بلا كلمة مرور يُرفض.
  - ثم `docker compose down -v`.
- [x] `docker compose config -q` ينجح.
- [x] اختبارات صلاحيات لكل نقطة API جديدة: لا نقاط API جديدة؛ فحص api بمقبس TCP لا بمسار.
- [x] سجل تدقيق: لا أحداث بعد (T-005).
- [ ] فحص التبعيات والصور (`pip-audit`، وفحص CVE، و SBOM، والتوقيع): T-003.
- [x] العقود المتأثرة: لا عقود متأثرة.
- [x] `python docs/architecture/deep-specs/_build/build.py --check` ينجح: `sources=65 lines=2582 reqs=220 errors=0`

## التزام القواعد الصلبة (CLAUDE.md §3)
- [ ] لا ميزة أو مكتبة خارج النطاق. **يحتاج قرار المراجع:** `uvicorn` و `PyYAML` (أدناه).
- [x] لا أرقام بلا إسناد، ولا ادعاءات مطلقة.
- [x] لا اتصال صادر جديد، ولا أسرار.

## افتراضات وأسئلة
- **سؤال (مكتبات):**
  - `uvicorn==0.54.0` خادم ASGI لازم لتشغيل FastAPI، بلا الإضافات `[standard]`.
  - `PyYAML==6.0.3` تبعية تطوير فقط لقراءة `compose.yaml` في الاختبارات.
  - كلاهما خارج قائمة §5.3 حرفياً. هل يكفي إدراجهما في T-012، أم يلزم CR؟
- `[افتراض]` إصدار OPA 1.23.0 (2026-11-26)؛ الأحدث 1.24.0 ما زال `-dev`.
- `[افتراض]` صورة `postgres` على trixie بدل alpine: صورة 16.16-alpine أُعيد بناؤها أمس، فاختيرت trixie (2026-11-26) التزاماً بعمر أسبوعين.
- `[افتراض]` فحص صحة `opa` بـ `opa eval` و `http.send` إلى `/health`، لأن الصورة الثابتة بلا shell ولا عميل HTTP. اختُبر أنه يفشل عند منفذ ميت.
- `[افتراض]` `WEB_HOST_PORT=8088` افتراضياً، لأن 8080 شائع الانشغال على أجهزة المطورين.
- `[افتراض]` تهيئة المخططات بسكربت `initdb` مرة واحدة على قاعدة فارغة. الهجرات المتدرجة بـ Alembic (DS-10.R012) تأتي مع أول جداول في T-005.
- `[افتراض]` الإنتاج (Helm و CloudFormation، ومفاتيح KMS/Vault، و mTLS) خارج T-002 (T-306).
- ملاحظة: `worker` هيكل نبض فقط حتى T-008، ولا يتصل بقاعدة البيانات بعد.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
