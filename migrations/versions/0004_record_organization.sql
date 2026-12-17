-- Existing versions receive explicit legacy defaults; text, version IDs and times stay unchanged.
ALTER TABLE public.record_versions
    ADD COLUMN record_type text NOT NULL DEFAULT 'note'
        CHECK (record_type IN ('task','commitment','decision','question','blocker','note')),
    ADD COLUMN status text NOT NULL DEFAULT 'open'
        CHECK (status IN ('open','in_progress','waiting','done','cancelled')),
    ADD COLUMN priority text NOT NULL DEFAULT 'normal'
        CHECK (priority IN ('urgent','high','normal','low')),
    ADD COLUMN tags text[] NOT NULL DEFAULT '{}' CHECK (cardinality(tags) <= 10),
    ADD COLUMN deadline_at timestamptz,
    ADD COLUMN source_channel text NOT NULL DEFAULT 'browser' CHECK (source_channel='browser');

CREATE FUNCTION auth.check_record_tags() RETURNS trigger LANGUAGE plpgsql
    SET search_path=pg_catalog,pg_temp AS $$
DECLARE tag text;
BEGIN
    FOREACH tag IN ARRAY NEW.tags LOOP
        IF tag IS NULL OR length(btrim(tag)) NOT BETWEEN 1 AND 32 OR octet_length(tag)>96
           OR tag ~ '[[:cntrl:],]' THEN RAISE EXCEPTION 'Invalid tag'; END IF;
    END LOOP;
    RETURN NEW;
END; $$;
CREATE TRIGGER check_record_tags BEFORE INSERT ON public.record_versions
    FOR EACH ROW EXECUTE FUNCTION auth.check_record_tags();

CREATE OR REPLACE FUNCTION auth.audit_record_version() RETURNS trigger LANGUAGE plpgsql
    SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE head public.records; previous public.record_versions; fields text[] := '{}'; op text;
BEGIN
    SELECT * INTO head FROM public.records WHERE tenant_id=NEW.tenant_id AND id=NEW.record_id;
    IF head.id IS NULL OR head.deleted_at IS NOT NULL OR head.current_version <> NEW.version
       OR head.archived <> NEW.archived THEN RAISE EXCEPTION 'Invalid record version'; END IF;
    IF NEW.version = 1 THEN
        op := 'record.created'; fields := ARRAY['title','description','record_type','status','priority','tags','deadline_at'];
    ELSE
        SELECT * INTO previous FROM public.record_versions
            WHERE tenant_id=NEW.tenant_id AND record_id=NEW.record_id AND version=NEW.version-1;
        IF previous.id IS NULL THEN RAISE EXCEPTION 'Previous version required'; END IF;
        IF NOT (NEW.status=previous.status OR
            (previous.status='open' AND NEW.status IN ('in_progress','waiting','done','cancelled')) OR
            (previous.status='in_progress' AND NEW.status IN ('open','waiting','done','cancelled')) OR
            (previous.status='waiting' AND NEW.status IN ('open','in_progress','done','cancelled')) OR
            (previous.status IN ('done','cancelled') AND NEW.status='open')) THEN
            RAISE EXCEPTION 'Invalid status transition';
        END IF;
        op := CASE WHEN NOT previous.archived AND NEW.archived
                   THEN 'record.archived' ELSE 'record.edited' END;
        IF previous.title <> NEW.title THEN fields := array_append(fields,'title'); END IF;
        IF previous.description <> NEW.description THEN fields := array_append(fields,'description'); END IF;
        IF previous.archived <> NEW.archived THEN fields := array_append(fields,'archived'); END IF;
        IF previous.record_type IS DISTINCT FROM NEW.record_type THEN fields := array_append(fields,'record_type'); END IF;
        IF previous.status IS DISTINCT FROM NEW.status THEN fields := array_append(fields,'status'); END IF;
        IF previous.priority IS DISTINCT FROM NEW.priority THEN fields := array_append(fields,'priority'); END IF;
        IF previous.tags IS DISTINCT FROM NEW.tags THEN fields := array_append(fields,'tags'); END IF;
        IF previous.deadline_at IS DISTINCT FROM NEW.deadline_at THEN fields := array_append(fields,'deadline_at'); END IF;
    END IF;
    INSERT INTO public.audit_events(tenant_id,actor_id,operation,request_id,object_id,
                                   object_version,previous_version,changed_fields)
        VALUES(NEW.tenant_id,NEW.owner_id,op,current_setting('keeptabs.request_id')::uuid,
               NEW.record_id,NEW.version,NULLIF(NEW.version-1,0),fields);
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION auth.check_record_tags() FROM PUBLIC;
INSERT INTO auth.events(actor_kind,operation,request_id)
    VALUES('operator','records.organization_schema_migrated',gen_random_uuid());
