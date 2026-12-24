-- 0065 (T-205-link، Q-337): سعر النموذج غير المحلي مرجع كغيره (C31، C9؛ DS-07.R003): مصدر، ودليل،
-- وتاريخ سريان، واعتماد غير من سجله. المفتاح «المحول/النموذج»، والسعر لكل مليون توكن: value للمدخلة
-- و output_value للمخرجة، بقرار واحد. لا صف افتراضي، وسعر إعداد التوجيه لا يُنسخ إلى هنا.

ALTER TABLE measurement.reference_values
    ADD COLUMN output_value numeric,
    DROP CONSTRAINT reference_values_kind_check,
    DROP CONSTRAINT reference_values_key_check,
    ADD CONSTRAINT reference_values_kind_check CHECK (
        kind IN ('hour_cost', 'regional_median', 'local_model_cost', 'exchange_rate',
                 'model_price')),
    ADD CONSTRAINT reference_values_key_check CHECK (
        key ~ CASE kind WHEN 'model_price'
                        THEN '^[a-z][a-z0-9_-]{0,49}/[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$'
                        ELSE '^[a-z][a-z0-9_]{1,59}$' END),
    ADD CONSTRAINT reference_values_output_price CHECK (
        (kind = 'model_price') = (output_value IS NOT NULL)
        AND output_value > 0 AND output_value < 1e15 AND scale(output_value) <= 6);
COMMENT ON COLUMN measurement.reference_values.output_value IS
    'سعر مليون توكن مخرجة لنموذج غير محلي؛ value سعر المدخلة.';
