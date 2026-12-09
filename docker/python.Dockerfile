# صورة api و worker. الصورة الأساسية مثبتة بالإصدار والبصمة (digest).
# alpine3.25: صفر ثغرات حرجة أو عالية في فحص Trivy (A9)، بخلاف slim-trixie (54 عالية، 47 بلا إصلاح).
FROM python:3.12.16-alpine3.25@sha256:5d6f524024bca435ef0e1202bdc601fa883718491fc0a53bd139d08aeef2d419

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

# التثبيت من القفل بالبصمات فقط (Q-04): كل تبعية مباشرة ومتعدية بإصدار وبصمة، ولا حل تبعيات هنا.
COPY requirements.lock ./
RUN pip install --require-hashes --no-deps -r requirements.lock

COPY app ./app
COPY config ./config
# عقود البيانات (T-004): app/shared/contracts.py يحمّلها من هذا المسار، لا من الشبكة.
COPY docs/architecture/03-data-contracts ./docs/architecture/03-data-contracts
# هجرات SQL المرقّمة (T-005): تطبّقها خدمة migrate عبر app/shared/migrate.py.
COPY migrations ./migrations

RUN adduser -S -D -H -u 10001 mansati
USER 10001
