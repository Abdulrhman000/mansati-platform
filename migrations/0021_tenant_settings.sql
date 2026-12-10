-- 0021 (T-014-cont): إعدادات المستأجر خلف authorize() (Q-75، Q-83، DS-12.R005).
--
-- timezone (0015) يضبطه مدير النظام الآن؛ صحة الاسم من قاعدة tzdata في التطبيق (cron.load_zone).
-- sovereign_adapters: محولات sovereign_private التي اعتمدها المستأجر صراحة (CLAUDE.md §3.7)، بدل
-- approved_tenants في config/model-routing.yaml. فارغة = لا اعتماد، فلا يصل إليها شيء من بياناته.
ALTER TABLE identity.tenants
    ADD COLUMN sovereign_adapters text[] NOT NULL DEFAULT '{}'
        CHECK (cardinality(sovereign_adapters) <= 20
               AND array_position(sovereign_adapters, NULL) IS NULL);

GRANT UPDATE (timezone, sovereign_adapters) ON identity.tenants TO mansati_app;
