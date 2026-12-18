CREATE FUNCTION auth.mcp_grants_for_browser()
RETURNS TABLE(connection_id uuid,record_id uuid,version bigint,current_version bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT g.connection_id,g.record_id,g.version,r.current_version
    FROM auth.mcp_grants g JOIN public.records r ON r.tenant_id=g.tenant_id AND r.id=g.record_id AND r.owner_id=g.owner_id
    JOIN auth.mcp_connections c ON c.id=g.connection_id AND c.tenant_id=g.tenant_id AND c.owner_id=g.owner_id
    WHERE current_setting('keeptabs.channel',true)='browser'
      AND g.tenant_id::text=current_setting('keeptabs.tenant_id',true)
      AND g.owner_id::text=current_setting('keeptabs.user_id',true)
      AND NOT c.revoked AND r.deleted_at IS NULL
    ORDER BY g.connection_id,g.record_id LIMIT 800
$$;
CREATE FUNCTION auth.bound_mcp_grants() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM 1 FROM auth.mcp_connections WHERE id=NEW.connection_id FOR UPDATE;
    IF NOT EXISTS(SELECT 1 FROM auth.mcp_grants WHERE connection_id=NEW.connection_id AND record_id=NEW.record_id)
       AND (SELECT count(*) FROM auth.mcp_grants g JOIN public.records r ON r.id=g.record_id AND r.tenant_id=g.tenant_id AND r.owner_id=g.owner_id WHERE g.connection_id=NEW.connection_id AND r.deleted_at IS NULL)>=100 THEN
        RAISE EXCEPTION 'Disclosure limit reached'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER bound_mcp_grants BEFORE INSERT ON auth.mcp_grants
    FOR EACH ROW EXECUTE FUNCTION auth.bound_mcp_grants();

CREATE FUNCTION auth.guard_proposal() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'mcp'
       OR current_setting('keeptabs.propose',true) IS DISTINCT FROM 'true'
       OR NEW.connection_id::text IS DISTINCT FROM current_setting('keeptabs.connection_id',true)
       OR NEW.tenant_id::text IS DISTINCT FROM current_setting('keeptabs.tenant_id',true)
       OR NEW.owner_id::text IS DISTINCT FROM current_setting('keeptabs.user_id',true) THEN
        RAISE EXCEPTION 'Proposal denied'; END IF;
    PERFORM 1 FROM auth.mcp_connections WHERE id=NEW.connection_id FOR UPDATE;
    IF (SELECT count(*) FROM public.record_proposals WHERE tenant_id=NEW.tenant_id AND owner_id=NEW.owner_id
        AND connection_id=NEW.connection_id AND NOT purged)>=1000 THEN
        RAISE EXCEPTION 'Proposal intake limit reached'; END IF;
    IF NEW.target_record_id IS NOT NULL THEN
        PERFORM r.id FROM public.records r JOIN public.record_versions v
            ON v.tenant_id=r.tenant_id AND v.record_id=r.id AND v.version=r.current_version
            WHERE r.tenant_id=NEW.tenant_id AND r.owner_id=NEW.owner_id AND r.id=NEW.target_record_id
              AND r.current_version=NEW.expected_version AND v.id=NEW.target_version_id
              AND NOT r.archived AND r.deleted_at IS NULL FOR SHARE OF r;
        IF NOT FOUND THEN RAISE EXCEPTION 'Proposal target unavailable'; END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER guard_proposal BEFORE INSERT ON public.record_proposals
    FOR EACH ROW EXECUTE FUNCTION auth.guard_proposal();

CREATE FUNCTION auth.mcp_allow_source(s text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE b bigint; changed integer;
BEGIN
    IF length(s)<>64 THEN RETURN false; END IF;
    b:=floor(extract(epoch FROM clock_timestamp())/60);
    DELETE FROM auth.request_limits WHERE bucket<b-1;
    INSERT INTO auth.request_limits VALUES(s,'mcp',b,1) ON CONFLICT(source_hash,operation,bucket)
        DO UPDATE SET requests=auth.request_limits.requests+1 WHERE auth.request_limits.requests<120;
    GET DIAGNOSTICS changed=ROW_COUNT;
    RETURN changed=1;
END;
$$;
CREATE FUNCTION auth.mcp_policy_for_browser() RETURNS TABLE(enabled boolean,allow_proposals boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT coalesce(p.enabled,false),coalesce(p.allow_proposals,false)
    FROM (SELECT 1) AS singleton LEFT JOIN auth.mcp_policies p
      ON p.tenant_id::text=current_setting('keeptabs.tenant_id',true)
      AND current_setting('keeptabs.channel',true)='browser'
$$;

REVOKE ALL ON FUNCTION auth.mcp_grants_for_browser(),auth.bound_mcp_grants(),auth.guard_proposal(),
    auth.mcp_allow_source(text),auth.mcp_policy_for_browser() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.mcp_grants_for_browser(),auth.mcp_allow_source(text),
    auth.mcp_policy_for_browser() TO keeptabs_runtime;

-- PostgreSQL requires UPDATE on at least one column for SELECT ... FOR SHARE.
-- Only the immutable ID is granted; the guard rejects changing it. Payload and
-- acceptance updates remain available only through narrow definer functions.
GRANT UPDATE(id) ON public.record_proposals TO keeptabs_runtime;
CREATE FUNCTION auth.guard_proposal_identity() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
       OR NEW.owner_id IS DISTINCT FROM OLD.owner_id OR NEW.connection_id IS DISTINCT FROM OLD.connection_id
       OR NEW.target_record_id IS DISTINCT FROM OLD.target_record_id
       OR NEW.expected_version IS DISTINCT FROM OLD.expected_version
       OR NEW.target_version_id IS DISTINCT FROM OLD.target_version_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'Immutable proposal identity'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER guard_proposal_identity BEFORE UPDATE ON public.record_proposals
    FOR EACH ROW EXECUTE FUNCTION auth.guard_proposal_identity();
REVOKE ALL ON FUNCTION auth.guard_proposal_identity() FROM PUBLIC;
-- The owner role can remove scoped synthetic fixtures/perform maintenance.
-- Runtime has neither this policy role nor DELETE privilege.
CREATE POLICY proposal_operator_cleanup ON public.record_proposals FOR DELETE TO keeptabs_migrator
USING (tenant_id::text=current_setting('keeptabs.tenant_id',true)
       AND owner_id::text=current_setting('keeptabs.user_id',true));

CREATE FUNCTION auth.audit_mcp_denial(code text,r uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE t uuid;u uuid;cid uuid;
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'mcp'
       OR code NOT IN ('INVALID_REQUEST','NOT_FOUND','STALE_UPDATE','DENIED','UNAVAILABLE') THEN RETURN false; END IF;
    t:=nullif(current_setting('keeptabs.tenant_id',true),'')::uuid;
    u:=nullif(current_setting('keeptabs.user_id',true),'')::uuid;
    cid:=nullif(current_setting('keeptabs.connection_id',true),'')::uuid;
    IF cid IS NULL OR t IS NULL OR u IS NULL THEN RETURN false; END IF;
    INSERT INTO auth.events(actor_kind,actor_id,tenant_id,connection_id,operation,request_id)
        VALUES('user',u,t,cid,'mcp.denied.'||code,r);
    RETURN true;
END;
$$;
REVOKE ALL ON FUNCTION auth.audit_mcp_denial(text,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.audit_mcp_denial(text,uuid) TO keeptabs_runtime;
