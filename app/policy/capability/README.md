# `capability`: سجل القدرات والباقات (C15، S1؛ T-014)

- `catalog.py`: كتالوج الباقات `config/tiers/*.yaml` وتوقيعه `catalog.sig` (Ed25519، نموذج ثقة الرخصة).
- `entitlement.py`: الاستحقاق الفعلي (الرخصة ∩ الباقة ∩ لوحة المفاتيح)، و `capability_check` و `quota_check` والعتبة وسقوف التوكنز. حتمي.
- `service.py`: الخدمة فوق القاعدة (`policy.capability_settings`، الهجرة 0020).
- `routes.py`: `GET /admin/capabilities` و `PATCH /admin/capabilities/{name}`.
- `devtool.py`: توقيع الكتالوج للتطوير.

## تعديل الكتالوج
الأرقام والحدود بيانات (DS-12.R014): عدّل ملف الباقة، ثم أعد التوقيع. في الإنتاج يوقّع المالك بمفتاحه
الإنتاجي (مفتاح الرخص نفسه) خارج المنتج، ويُشحن `config/tiers/catalog.sig` مع الصورة. أي تعديل بلا توقيع
جديد ← لا إقلاع.

## التطوير
1. `MANSATI_ENVIRONMENT=development python -m app.policy.capability.devtool`
   يكتب `config/tiers/catalog.sig` (خارج git) ويطبع `MANSATI_TIER_CATALOG_DEV_PUBLIC_KEY=...`.
2. ضع القيمة في `.env` باسم `TIER_CATALOG_DEV_PUBLIC_KEY` (وفي بيئتك لتشغيل الأدوات محلياً).
3. أعد الخطوتين بعد أي تعديل في `config/tiers/`.

`MANSATI_TIER_CATALOG_SIGNATURE_FILE` يشير إلى توقيع في مكان آخر (الاختبارات)، ومرفوض في الإنتاج.
