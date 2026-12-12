-- 0033 (T-105): أصل النسخة «حزمة مرجعية» (C3 «حزم مرجعية في V1.0»؛ DS-06.R003، DS-06.R005).
--   - versions.origin يقبل pack: مسودة أنشأها مدير المستأجر من حزمة في config/framework_packs عبر
--     مسار الاستيراد نفسه (T-104). لا ملف مرفوع (source_file_id فارغ)؛ هوية الحزمة وبصمتها في حدث
--     التدقيق framework.imported. النشر يبقى فعلاً بشرياً منفصلاً، ومحفزات 0032 كما هي.

ALTER TABLE framework.versions DROP CONSTRAINT versions_origin_check;
ALTER TABLE framework.versions ADD CONSTRAINT versions_origin_check
    CHECK (origin IN ('manual', 'xlsx', 'document', 'copy', 'pack'));
