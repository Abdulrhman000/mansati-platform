# صورة postgres: PostgreSQL 16 على alpine3.25 مثبتة بالبصمة (A9).
# - ترقية حزم alpine لإغلاق الثغرات المُصلحة.
# - حذف gosu: ثنائي Go قديم (1 حرجة و 25 عالية في مكتبته القياسية)، ولا حاجة إليه
#   لأن الحاوية تعمل بالمستخدم postgres مباشرة، فلا يخفض سكربت الدخول الصلاحيات.
FROM postgres:16.16-alpine3.25@sha256:8b1bbf3ac5d470303d7527c747efb286ceda32b3eded14a0af0f5be860c1f8c6

RUN apk upgrade --no-cache && rm -f /usr/local/bin/gosu
COPY docker/postgres/initdb /docker-entrypoint-initdb.d
USER postgres
