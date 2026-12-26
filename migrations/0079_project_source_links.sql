-- 0079 (T-410، الشريحة 3؛ DS-10.R003، DS-11.R010): ربط المصدر بالمشروع وفكه.
--   - work.guard_project_source: الربط كأي كتابة في المشروع: مشروع مفتوح (touch_project)، ومن ربطه مالك
--     نشط فيه. والجهة والمصدر بمفتاحي 0076 و 0077.
--   - work.drop_project_source: طريق الفك الوحيد، لمشروع مفتوح. لا DELETE لدور التطبيق.
-- صلاحية المصدر نفسه (source.manage) في authorize()، لأن أدوار المنصة ليست في مخطط work.

CREATE FUNCTION work.guard_project_source() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'work: a source link does not change' USING ERRCODE = 'check_violation';
    END IF;
    PERFORM work.touch_project(NEW.tenant_id, NEW.project_id);
    IF NOT EXISTS (SELECT 1 FROM work.project_members m
                    WHERE m.tenant_id = NEW.tenant_id AND m.project_id = NEW.project_id
                      AND m.user_id = NEW.added_by AND m.role = 'owner'
                      AND m.removed_at IS NULL) THEN
        RAISE EXCEPTION 'work: an owner of the project links a source'
            USING ERRCODE = 'check_violation', CONSTRAINT = 'not_an_owner';
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER guard_project_source BEFORE INSERT OR UPDATE ON work.project_sources
    FOR EACH ROW EXECUTE FUNCTION work.guard_project_source();

CREATE FUNCTION work.drop_project_source(p_project uuid, p_source uuid) RETURNS boolean
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    tenant uuid := identity.current_tenant();
BEGIN
    IF NOT EXISTS (SELECT 1 FROM work.project_sources s
                    WHERE s.tenant_id = tenant AND s.project_id = p_project
                      AND s.source_id = p_source) THEN
        RETURN false;
    END IF;
    PERFORM work.touch_project(tenant, p_project);
    DELETE FROM work.project_sources s
     WHERE s.tenant_id = tenant AND s.project_id = p_project AND s.source_id = p_source;
    RETURN FOUND;
END
$$;
REVOKE ALL ON FUNCTION work.guard_project_source(), work.drop_project_source(uuid, uuid)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION work.drop_project_source(uuid, uuid) TO mansati_app;
