# صورة api و worker. الصورة الأساسية مثبتة بالإصدار والبصمة (digest).
# alpine3.25: صفر ثغرات حرجة أو عالية في فحص Trivy (A9)، بخلاف slim-trixie (54 عالية، 47 بلا إصلاح).
FROM python:3.12.16-alpine3.25@sha256:5d6f524024bca435ef0e1202bdc601fa883718491fc0a53bd139d08aeef2d419

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# إصلاحات حزم Alpine الصادرة بعد بناء الصورة الأساسية (A9، Q-287)، كما في الصورتين الأخريين.
RUN apk upgrade --no-cache

WORKDIR /srv

# التثبيت من القفل بالبصمات فقط (Q-04): كل تبعية مباشرة ومتعدية بإصدار وبصمة، ولا حل تبعيات هنا.
COPY requirements.lock ./
# ثم تُزال أدوات التثبيت من صورة التشغيل (Q-114): pip و setuptools و wheel لا يحتاجها التطبيق، وكانت
# مصدر ثغرات (pip 25.0.1). تُحذف معها عجلات ensurepip المضمّنة كي لا تُعاد ولا يلتقطها الفحص.
RUN pip install --require-hashes --no-deps -r requirements.lock \
    && python -m pip uninstall -y pip setuptools wheel \
    && rm -rf /usr/local/lib/python3.12/ensurepip/_bundled \
    && ! python -c "import pip" 2>/dev/null

COPY app ./app
COPY config ./config
# ملفات وصف المهارات (T-114): app/agents/manifest.py يقرأ الكتالوج من هذا المسار عند الإقلاع.
COPY skills ./skills
# عقود البيانات (T-004): app/shared/contracts.py يحمّلها من هذا المسار، لا من الشبكة.
COPY docs/architecture/03-data-contracts ./docs/architecture/03-data-contracts
# هجرات SQL المرقّمة (T-005): تطبّقها خدمة migrate عبر app/shared/migrate.py.
COPY migrations ./migrations

RUN adduser -S -D -H -u 10001 mansati \
    && mkdir -p /srv/files && chown 10001 /srv/files && chmod 700 /srv/files
# /srv/files: نقطة تركيب مجلد files في compose.yaml (Q-239). Docker ينسخ ملكيته إلى المجلد المسمّى عند
# أول إنشاء، فيكتب فيه المستخدم 10001 والجذر للقراءة فقط.
USER 10001
