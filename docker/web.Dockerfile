# صورة web (C14، T-011): بناء متعدد المراحل.
# 1) node مثبت بالبصمة يبني الحزمة من package-lock.json (npm ci، بلا سكربتات تثبيت، web/.npmrc).
#    لا تُشحن هذه المرحلة؛ لا node ولا node_modules في الصورة النهائية.
# 2) nginx غير مميز مثبت بالبصمة يخدم dist، مع ترقية حزم alpine لإغلاق الثغرات المُصلحة (A9).
#    الصورة الأصلية (2026-10-19) تحمل 1 حرجة و 26 عالية، كلها لها إصلاح في alpine 3.24.
FROM node:24.24.0-alpine3.25@sha256:0b019592717d952c939500c73f855a8441f7b6d0b9ad4b4cdcaf086c7de477c4 AS build

ENV NPM_CONFIG_UPDATE_NOTIFIER=false \
    NPM_CONFIG_AUDIT=false \
    NPM_CONFIG_FUND=false
WORKDIR /web
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY web/index.html web/tsconfig.json web/vite.config.ts ./
COPY web/src ./src
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.31.7-alpine3.24@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e

USER root
RUN apk upgrade --no-cache
USER 101

COPY --from=build /web/dist /usr/share/nginx/html
COPY docker/web/default.conf.template /etc/nginx/templates/default.conf.template
# هيكل الواجهة: classic ما لم يُضبط غيره عند التشغيل، بلا بناء جديد.
ENV WEB_SHELL=classic
COPY --chmod=0555 docker/web/05-web-shell.sh /docker-entrypoint.d/05-web-shell.sh
