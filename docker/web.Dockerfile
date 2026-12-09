# صورة web: nginx غير مميز مثبت بالبصمة، مع ترقية حزم alpine لإغلاق الثغرات المُصلحة (A9).
# الصورة الأصلية (2026-10-19) تحمل 1 حرجة و 26 عالية، كلها لها إصلاح في alpine 3.24.
FROM nginxinc/nginx-unprivileged:1.31.7-alpine3.24@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e

USER root
RUN apk upgrade --no-cache
USER 101

COPY web/public /usr/share/nginx/html
COPY docker/web/default.conf.template /etc/nginx/templates/default.conf.template
