ALTER TABLE public.audit_events DROP CONSTRAINT audit_events_operation_check;
ALTER TABLE public.audit_events ADD CONSTRAINT audit_events_operation_check CHECK (
    operation IN ('workspace.provisioned', 'record.created', 'record.edited',
                  'record.archived', 'record.deleted')
);
ALTER TABLE public.audit_events ADD COLUMN object_id uuid;
ALTER TABLE public.audit_events ADD COLUMN object_version bigint;
ALTER TABLE public.audit_events ADD COLUMN previous_version bigint;
ALTER TABLE public.audit_events ADD COLUMN changed_fields text[] NOT NULL DEFAULT '{}';

CREATE TABLE public.records (
    id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    current_version bigint NOT NULL CHECK (current_version > 0),
    archived boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    trust text NOT NULL DEFAULT 'untrusted' CHECK (trust = 'untrusted'),
    delivery_channel text NOT NULL DEFAULT 'browser' CHECK (delivery_channel = 'browser'),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, id, owner_id),
    FOREIGN KEY (tenant_id, owner_id) REFERENCES public.workspaces(id, owner_id)
);
CREATE TABLE public.record_versions (
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL,
    record_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    version bigint NOT NULL CHECK (version > 0),
    title text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 200
                              AND octet_length(title) <= 800),
    description text NOT NULL CHECK (length(description) <= 10000
                                     AND octet_length(description) <= 24000),
    archived boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (tenant_id, id),
    UNIQUE (tenant_id, record_id, version),
    FOREIGN KEY (tenant_id, record_id, owner_id) REFERENCES public.records(tenant_id, id, owner_id)
);
CREATE INDEX inbox_order ON public.records(tenant_id, owner_id, archived, created_at DESC, id DESC)
    WHERE deleted_at IS NULL;

ALTER TABLE public.records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.records FORCE ROW LEVEL SECURITY;
CREATE POLICY record_private ON public.records
    USING (tenant_id::text = current_setting('keeptabs.tenant_id', true)
           AND owner_id::text = current_setting('keeptabs.user_id', true)
           AND EXISTS (SELECT 1 FROM public.workspaces w
                       WHERE w.id = tenant_id AND w.owner_id = records.owner_id AND w.active))
    WITH CHECK (tenant_id::text = current_setting('keeptabs.tenant_id', true)
                AND owner_id::text = current_setting('keeptabs.user_id', true)
                AND EXISTS (SELECT 1 FROM public.workspaces w
                            WHERE w.id = tenant_id AND w.owner_id = records.owner_id AND w.active));
ALTER TABLE public.record_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.record_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY version_private ON public.record_versions
    USING (tenant_id::text = current_setting('keeptabs.tenant_id', true)
           AND owner_id::text = current_setting('keeptabs.user_id', true)
           AND EXISTS (SELECT 1 FROM public.records r
                       WHERE r.tenant_id = record_versions.tenant_id AND r.id = record_id
                             AND r.owner_id = record_versions.owner_id))
    WITH CHECK (tenant_id::text = current_setting('keeptabs.tenant_id', true)
                AND owner_id::text = current_setting('keeptabs.user_id', true)
                AND EXISTS (SELECT 1 FROM public.records r
                            WHERE r.tenant_id = record_versions.tenant_id AND r.id = record_id
                                  AND r.owner_id = record_versions.owner_id));

CREATE FUNCTION auth.guard_record_change() RETURNS trigger LANGUAGE plpgsql
    SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.current_version <> 1 OR NEW.archived OR NEW.deleted_at IS NOT NULL THEN
            RAISE EXCEPTION 'Invalid initial record';
        END IF;
    ELSE
        IF OLD.deleted_at IS NOT NULL OR NEW.id <> OLD.id OR NEW.tenant_id <> OLD.tenant_id
           OR NEW.owner_id <> OLD.owner_id OR NEW.created_at <> OLD.created_at
           OR NEW.current_version <> OLD.current_version + 1
           OR (OLD.archived AND NOT NEW.archived) THEN
            RAISE EXCEPTION 'Invalid record transition';
        END IF;
        NEW.updated_at := clock_timestamp();
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER guard_record_change BEFORE INSERT OR UPDATE ON public.records
    FOR EACH ROW EXECUTE FUNCTION auth.guard_record_change();

-- A head cannot commit without its matching immutable version. Purge must leave
-- neither a current version nor any historical payload. Deferred checks let one
-- atomic transaction write head, version and audit in their necessary order.
CREATE FUNCTION auth.verify_record_head() RETURNS trigger LANGUAGE plpgsql
    SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE head public.records;
BEGIN
    SELECT * INTO head FROM public.records WHERE tenant_id=NEW.tenant_id AND id=NEW.id;
    IF head.deleted_at IS NOT NULL THEN
        IF EXISTS (SELECT 1 FROM public.record_versions
                   WHERE tenant_id=head.tenant_id AND record_id=head.id) THEN
            RAISE EXCEPTION 'Purge left content';
        END IF;
    ELSIF NOT EXISTS (SELECT 1 FROM public.record_versions WHERE tenant_id=head.tenant_id
                     AND record_id=head.id AND version=head.current_version
                     AND owner_id=head.owner_id AND archived=head.archived) THEN
        RAISE EXCEPTION 'Record version required';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER verify_record_head AFTER INSERT OR UPDATE ON public.records
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION auth.verify_record_head();

CREATE FUNCTION auth.audit_record_version() RETURNS trigger LANGUAGE plpgsql
    SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE head public.records; previous public.record_versions; fields text[] := '{}'; op text;
BEGIN
    SELECT * INTO head FROM public.records WHERE tenant_id=NEW.tenant_id AND id=NEW.record_id;
    IF head.id IS NULL OR head.deleted_at IS NOT NULL OR head.current_version <> NEW.version
       OR head.archived <> NEW.archived THEN RAISE EXCEPTION 'Invalid record version'; END IF;
    IF NEW.version = 1 THEN
        op := 'record.created'; fields := ARRAY['title','description'];
    ELSE
        SELECT * INTO previous FROM public.record_versions
            WHERE tenant_id=NEW.tenant_id AND record_id=NEW.record_id AND version=NEW.version-1;
        IF previous.id IS NULL THEN RAISE EXCEPTION 'Previous version required'; END IF;
        op := CASE WHEN NOT previous.archived AND NEW.archived
                   THEN 'record.archived' ELSE 'record.edited' END;
        IF previous.title <> NEW.title THEN fields := array_append(fields,'title'); END IF;
        IF previous.description <> NEW.description THEN fields := array_append(fields,'description'); END IF;
        IF previous.archived <> NEW.archived THEN fields := array_append(fields,'archived'); END IF;
    END IF;
    INSERT INTO public.audit_events(tenant_id,actor_id,operation,request_id,object_id,
                                   object_version,previous_version,changed_fields)
        VALUES(NEW.tenant_id,NEW.owner_id,op,current_setting('keeptabs.request_id')::uuid,
               NEW.record_id,NEW.version,NULLIF(NEW.version-1,0),fields);
    RETURN NEW;
END;
$$;
CREATE TRIGGER audit_record_version AFTER INSERT ON public.record_versions
    FOR EACH ROW EXECUTE FUNCTION auth.audit_record_version();

CREATE FUNCTION auth.audit_record_purge() RETURNS trigger LANGUAGE plpgsql
    SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN
        INSERT INTO public.audit_events(tenant_id,actor_id,operation,request_id,object_id,
                                       object_version,previous_version,changed_fields)
            VALUES(NEW.tenant_id,NEW.owner_id,'record.deleted',
                   current_setting('keeptabs.request_id')::uuid,NEW.id,
                   NEW.current_version,OLD.current_version,ARRAY['deleted']);
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER audit_record_purge AFTER UPDATE ON public.records
    FOR EACH ROW EXECUTE FUNCTION auth.audit_record_purge();

CREATE FUNCTION auth.purge_record(object uuid, expected bigint) RETURNS text LANGUAGE plpgsql
    SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE head public.records;
BEGIN
    SELECT * INTO head FROM public.records
        WHERE id=object AND tenant_id::text=current_setting('keeptabs.tenant_id',true)
              AND owner_id::text=current_setting('keeptabs.user_id',true) AND deleted_at IS NULL
        FOR UPDATE;
    IF head.id IS NULL THEN RETURN 'missing'; END IF;
    IF head.current_version IS DISTINCT FROM expected THEN RETURN 'conflict'; END IF;
    DELETE FROM public.record_versions WHERE tenant_id=head.tenant_id AND record_id=head.id;
    UPDATE public.records SET deleted_at=clock_timestamp(), current_version=current_version+1
        WHERE tenant_id=head.tenant_id AND id=head.id;
    RETURN 'deleted';
END;
$$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA auth FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON public.records TO keeptabs_runtime;
GRANT SELECT, INSERT ON public.record_versions TO keeptabs_runtime;
GRANT EXECUTE ON FUNCTION auth.purge_record(uuid,bigint) TO keeptabs_runtime;
