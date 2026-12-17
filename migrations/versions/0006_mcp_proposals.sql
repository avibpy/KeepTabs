CREATE TABLE public.record_proposals(
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    connection_id uuid NOT NULL,
    target_record_id uuid,
    expected_version bigint,
    target_version_id uuid,
    accepted_record_id uuid,
    accepted_version bigint,
    title text,
    description text,
    purged boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK ((purged AND title IS NULL AND description IS NULL) OR
        (NOT purged AND title IS NOT NULL AND description IS NOT NULL
         AND length(btrim(title)) BETWEEN 1 AND 200 AND octet_length(title)<=800
         AND length(description)<=10000 AND octet_length(description)<=24000)),
    CHECK ((target_record_id IS NULL AND expected_version IS NULL AND target_version_id IS NULL) OR
        (target_record_id IS NOT NULL AND expected_version>0 AND target_version_id IS NOT NULL)),
    FOREIGN KEY(tenant_id,owner_id) REFERENCES public.workspaces(id,owner_id),
    FOREIGN KEY(tenant_id,connection_id,owner_id) REFERENCES auth.mcp_connections(tenant_id,id,owner_id),
    FOREIGN KEY(tenant_id,target_record_id,owner_id) REFERENCES public.records(tenant_id,id,owner_id),
    UNIQUE(tenant_id,id,owner_id)
);
ALTER TABLE public.record_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.record_proposals FORCE ROW LEVEL SECURITY;
GRANT SELECT,INSERT ON public.record_proposals TO keeptabs_runtime;

CREATE FUNCTION auth.audit_proposal() RETURNS trigger LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF TG_OP='UPDATE' AND NEW IS NOT DISTINCT FROM OLD THEN RETURN NEW; END IF;
    INSERT INTO auth.events(actor_kind,actor_id,tenant_id,connection_id,operation,request_id,object_ids,object_versions)
        VALUES('user',NEW.owner_id,NEW.tenant_id,CASE WHEN TG_OP='INSERT' THEN NEW.connection_id ELSE NULL END,
            CASE WHEN NEW.purged THEN 'proposal.deleted' WHEN NEW.accepted_record_id IS NOT NULL THEN 'proposal.accepted' ELSE 'proposal.submitted' END,
            current_setting('keeptabs.request_id')::uuid,ARRAY[NEW.id],ARRAY[1::bigint]);
    RETURN NEW;
END;
$$;
CREATE TRIGGER audit_proposal AFTER INSERT OR UPDATE ON public.record_proposals
    FOR EACH ROW EXECUTE FUNCTION auth.audit_proposal();

CREATE FUNCTION auth.purge_proposal(obj uuid,r uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'browser' THEN RETURN false; END IF;
    PERFORM set_config('keeptabs.request_id',r::text,true);
    -- The definer must satisfy the browser read policy without requiring MCP INSERT authority.
    -- A separate UPDATE policy below permits only this owner; runtime has no UPDATE grant.
    UPDATE public.record_proposals SET title=NULL,description=NULL,purged=true WHERE id=obj AND NOT purged
        AND tenant_id::text=current_setting('keeptabs.tenant_id',true)
        AND owner_id::text=current_setting('keeptabs.user_id',true);
    RETURN FOUND;
END;
$$;
-- Split INSERT from SELECT so browser-only purge can satisfy WITH CHECK without
-- allowing browser or MCP callers a general UPDATE privilege.

CREATE POLICY proposal_private ON public.record_proposals FOR SELECT USING (
    tenant_id::text=current_setting('keeptabs.tenant_id',true)
    AND owner_id::text=current_setting('keeptabs.user_id',true)
    AND EXISTS(SELECT 1 FROM public.workspaces w WHERE w.id=tenant_id AND w.owner_id=record_proposals.owner_id AND w.active)
    AND (coalesce(nullif(current_setting('keeptabs.channel',true),''),'browser')='browser'
        OR (current_setting('keeptabs.channel',true)='mcp'
            AND connection_id::text=current_setting('keeptabs.connection_id',true)))
);
CREATE POLICY proposal_insert ON public.record_proposals FOR INSERT WITH CHECK (
    tenant_id::text=current_setting('keeptabs.tenant_id',true)
    AND owner_id::text=current_setting('keeptabs.user_id',true)
    AND current_setting('keeptabs.channel',true)='mcp'
    AND connection_id::text=current_setting('keeptabs.connection_id',true)
    AND current_setting('keeptabs.propose',true)='true' AND NOT purged
    AND accepted_record_id IS NULL AND accepted_version IS NULL
);
CREATE POLICY proposal_purge ON public.record_proposals FOR UPDATE USING (
    tenant_id::text=current_setting('keeptabs.tenant_id',true)
    AND owner_id::text=current_setting('keeptabs.user_id',true)
) WITH CHECK (current_setting('keeptabs.channel',true)='browser');

CREATE TABLE auth.mcp_rate_limits(
    connection_id uuid NOT NULL,bucket bigint NOT NULL,requests integer NOT NULL,
    PRIMARY KEY(connection_id,bucket)
);
CREATE FUNCTION auth.mcp_allow_request(cid uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE b bigint; changed integer;
BEGIN
    IF cid::text IS DISTINCT FROM current_setting('keeptabs.connection_id',true) THEN RETURN false; END IF;
    b:=floor(extract(epoch FROM clock_timestamp())/60);
    DELETE FROM auth.mcp_rate_limits WHERE bucket<b-1;
    INSERT INTO auth.mcp_rate_limits VALUES(cid,b,1) ON CONFLICT(connection_id,bucket)
        DO UPDATE SET requests=auth.mcp_rate_limits.requests+1 WHERE auth.mcp_rate_limits.requests<60;
    GET DIAGNOSTICS changed=ROW_COUNT;
    RETURN changed=1;
END;
$$;
CREATE FUNCTION auth.audit_mcp_read(objs uuid[],versions bigint[],r uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE t uuid;u uuid;cid uuid;
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'mcp'
       OR cardinality(objs) IS DISTINCT FROM cardinality(versions) THEN RETURN false; END IF;
    t:=nullif(current_setting('keeptabs.tenant_id',true),'')::uuid;
    u:=nullif(current_setting('keeptabs.user_id',true),'')::uuid;
    cid:=nullif(current_setting('keeptabs.connection_id',true),'')::uuid;
    IF cid IS NULL OR t IS NULL OR u IS NULL THEN RETURN false; END IF;
    INSERT INTO auth.events(actor_kind,actor_id,tenant_id,connection_id,operation,request_id,object_ids,object_versions)
        VALUES('user',u,t,cid,'mcp.read_delivered',r,objs,versions);
    RETURN true;
END;
$$;
REVOKE ALL ON FUNCTION auth.audit_proposal(),auth.purge_proposal(uuid,uuid),
    auth.mcp_allow_request(uuid),auth.audit_mcp_read(uuid[],bigint[],uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.purge_proposal(uuid,uuid),
    auth.mcp_allow_request(uuid),auth.audit_mcp_read(uuid[],bigint[],uuid) TO keeptabs_runtime;
