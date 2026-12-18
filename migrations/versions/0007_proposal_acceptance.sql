ALTER TABLE public.record_versions ADD COLUMN source_proposal_id uuid;
ALTER TABLE public.record_versions ADD COLUMN submission_connection_id uuid;
ALTER TABLE public.record_versions ADD COLUMN submission_client_id text;
ALTER TABLE public.record_versions ADD CONSTRAINT version_proposal_source FOREIGN KEY
    (tenant_id,source_proposal_id,owner_id) REFERENCES public.record_proposals(tenant_id,id,owner_id);

CREATE FUNCTION auth.bind_proposal_source() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE item public.record_proposals; client text;
BEGIN
    NEW.submission_connection_id:=NULL; NEW.submission_client_id:=NULL;
    IF NEW.source_proposal_id IS NOT NULL THEN
        IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'browser' THEN
            RAISE EXCEPTION 'Invalid proposal source'; END IF;
        SELECT * INTO item FROM public.record_proposals WHERE id=NEW.source_proposal_id
            AND tenant_id=NEW.tenant_id AND owner_id=NEW.owner_id AND NOT purged
            AND accepted_record_id IS NULL;
        IF item.id IS NULL OR item.title IS DISTINCT FROM NEW.title
           OR item.description IS DISTINCT FROM NEW.description THEN
            RAISE EXCEPTION 'Invalid proposal source'; END IF;
        SELECT client_id INTO client FROM auth.mcp_connections WHERE id=item.connection_id;
        IF client IS NULL THEN RAISE EXCEPTION 'Invalid proposal source'; END IF;
        NEW.submission_connection_id:=item.connection_id; NEW.submission_client_id:=client;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER bind_proposal_source BEFORE INSERT ON public.record_versions
    FOR EACH ROW EXECUTE FUNCTION auth.bind_proposal_source();

CREATE FUNCTION auth.accept_proposal(obj uuid,rec uuid,v bigint,r uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE item public.record_proposals;
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'browser' THEN RETURN false; END IF;
    SELECT * INTO item FROM public.record_proposals WHERE id=obj AND NOT purged
        AND accepted_record_id IS NULL
        AND tenant_id::text=current_setting('keeptabs.tenant_id',true)
        AND owner_id::text=current_setting('keeptabs.user_id',true) FOR UPDATE;
    IF item.id IS NULL OR NOT EXISTS(SELECT 1 FROM public.record_versions ver
        WHERE ver.tenant_id=item.tenant_id AND ver.owner_id=item.owner_id AND ver.record_id=rec
          AND ver.version=v AND ver.source_proposal_id=obj
          AND ver.title=item.title AND ver.description=item.description)
       THEN RETURN false; END IF;
    PERFORM set_config('keeptabs.request_id',r::text,true);
    UPDATE public.record_proposals SET accepted_record_id=rec,accepted_version=v WHERE id=obj;
    RETURN true;
END;
$$;
CREATE FUNCTION auth.purge_record_proposals() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE obj uuid;
BEGIN
    -- Payload purge is atomic with the existing record-version purge and audit.
    -- IDs/provenance remain tombstones. Arbitrary unrelated copies are not traced.
    IF OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL THEN
        FOR obj IN SELECT p.id FROM public.record_proposals p WHERE p.tenant_id=NEW.tenant_id
            AND p.owner_id=NEW.owner_id AND NOT p.purged
            AND (p.target_record_id=NEW.id OR p.accepted_record_id=NEW.id)
            ORDER BY p.id
        LOOP
            PERFORM auth.purge_proposal(obj,current_setting('keeptabs.request_id')::uuid);
        END LOOP;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER purge_record_proposals AFTER UPDATE ON public.records FOR EACH ROW
    EXECUTE FUNCTION auth.purge_record_proposals();
REVOKE ALL ON FUNCTION auth.accept_proposal(uuid,uuid,bigint,uuid),auth.purge_record_proposals() FROM PUBLIC;
REVOKE ALL ON FUNCTION auth.bind_proposal_source() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.accept_proposal(uuid,uuid,bigint,uuid) TO keeptabs_runtime;
