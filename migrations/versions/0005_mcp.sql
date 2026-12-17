ALTER TABLE auth.events ADD COLUMN connection_id uuid;
ALTER TABLE auth.events ADD COLUMN object_ids uuid[] NOT NULL DEFAULT '{}';
ALTER TABLE auth.events ADD COLUMN object_versions bigint[] NOT NULL DEFAULT '{}';

-- Identity enrollment remains operator-only. Runtime can resolve validated bearer
-- identities and manage only the current browser principal's consent/grants.
CREATE TABLE auth.mcp_clients(client_id text PRIMARY KEY, enabled boolean NOT NULL DEFAULT true);
CREATE TABLE auth.mcp_policies(
    tenant_id uuid PRIMARY KEY REFERENCES public.workspaces(id),
    enabled boolean NOT NULL DEFAULT false,
    allow_proposals boolean NOT NULL DEFAULT false
);
CREATE TABLE auth.mcp_connections(
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    client_id text NOT NULL REFERENCES auth.mcp_clients(client_id),
    allow_proposals boolean NOT NULL DEFAULT false,
    revoked boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY(tenant_id,owner_id) REFERENCES public.workspaces(id,owner_id),
    UNIQUE(tenant_id,id,owner_id)
);
CREATE UNIQUE INDEX mcp_active_connection ON auth.mcp_connections(tenant_id,owner_id,client_id)
    WHERE NOT revoked;
CREATE TABLE auth.mcp_grants(
    tenant_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    record_id uuid NOT NULL,
    version bigint NOT NULL,
    connection_id uuid NOT NULL,
    PRIMARY KEY(tenant_id,record_id,version,connection_id),
    FOREIGN KEY(tenant_id,record_id,owner_id) REFERENCES public.records(tenant_id,id,owner_id),
    FOREIGN KEY(tenant_id,connection_id,owner_id) REFERENCES auth.mcp_connections(tenant_id,id,owner_id)
);

CREATE FUNCTION auth.resolve_mcp(i text, sub text, client text, issued bigint, scopes text[], r uuid, proposing boolean DEFAULT false)
RETURNS TABLE(user_id uuid,tenant_id uuid,connection_id uuid,proposal_allowed boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE u auth.users; c auth.mcp_connections; p auth.mcp_policies;
BEGIN
    PERFORM set_config('keeptabs.tenant_id','',true);
    PERFORM set_config('keeptabs.user_id','',true);
    PERFORM set_config('keeptabs.channel','mcp',true);
    PERFORM set_config('keeptabs.connection_id','',true);
    PERFORM set_config('keeptabs.propose','false',true);
    PERFORM set_config('keeptabs.can_read','false',true);
    PERFORM set_config('keeptabs.request_id',r::text,true);
    SELECT * INTO u FROM auth.users WHERE issuer=i AND subject=sub AND active FOR SHARE;
    IF u.id IS NULL THEN RETURN; END IF;
    PERFORM set_config('keeptabs.tenant_id',u.workspace_id::text,true);
    PERFORM set_config('keeptabs.user_id',u.id::text,true);
    PERFORM 1 FROM public.workspaces WHERE id=u.workspace_id AND owner_id=u.id AND active FOR SHARE;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT * INTO p FROM auth.mcp_policies WHERE mcp_policies.tenant_id=u.workspace_id AND enabled FOR SHARE;
    IF p.tenant_id IS NULL THEN RETURN; END IF;
    IF proposing THEN
    SELECT conn.* INTO c FROM auth.mcp_connections conn JOIN auth.mcp_clients cl USING(client_id)
        WHERE conn.tenant_id=u.workspace_id AND conn.owner_id=u.id AND conn.client_id=client
          AND NOT conn.revoked AND cl.enabled AND to_timestamp(issued)>=conn.created_at FOR UPDATE OF conn FOR SHARE OF cl;
    ELSE
    SELECT conn.* INTO c FROM auth.mcp_connections conn JOIN auth.mcp_clients cl USING(client_id)
        WHERE conn.tenant_id=u.workspace_id AND conn.owner_id=u.id AND conn.client_id=client
          AND NOT conn.revoked AND cl.enabled AND to_timestamp(issued)>=conn.created_at FOR SHARE OF conn,cl;
    END IF;
    IF c.id IS NULL THEN RETURN; END IF;
    PERFORM set_config('keeptabs.connection_id',c.id::text,true);
    PERFORM set_config('keeptabs.can_read',coalesce('memory:read'=ANY(scopes),false)::text,true);
    PERFORM 1 FROM auth.mcp_grants WHERE mcp_grants.connection_id=c.id ORDER BY record_id FOR SHARE;
    user_id:=u.id; tenant_id:=u.workspace_id; connection_id:=c.id;
    proposal_allowed:=p.allow_proposals AND c.allow_proposals AND 'memory:read'=ANY(scopes) AND 'propose:memory'=ANY(scopes);
    PERFORM set_config('keeptabs.propose',coalesce(proposal_allowed,false)::text,true);
    RETURN NEXT;
END;
$$;

CREATE FUNCTION auth.mcp_readable(t uuid, u uuid, rec uuid, v bigint) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT current_setting('keeptabs.can_read',true)='true' AND EXISTS(SELECT 1 FROM auth.mcp_grants g
        JOIN auth.mcp_connections c ON c.id=g.connection_id AND c.tenant_id=g.tenant_id AND c.owner_id=g.owner_id
        JOIN auth.mcp_policies p ON p.tenant_id=c.tenant_id
        JOIN auth.mcp_clients cl ON cl.client_id=c.client_id
        JOIN auth.users us ON us.id=c.owner_id
        WHERE g.tenant_id=t AND g.owner_id=u AND g.record_id=rec AND g.version=v
          AND c.id::text=current_setting('keeptabs.connection_id',true)
          AND NOT c.revoked AND p.enabled AND cl.enabled AND us.active)
$$;
-- Restrictive policies supplement, rather than replace, existing tenant/owner RLS.
CREATE POLICY record_channel ON public.records AS RESTRICTIVE FOR SELECT USING (
    coalesce(nullif(current_setting('keeptabs.channel',true),''),'browser')='browser'
    OR (current_setting('keeptabs.channel',true)='mcp'
        AND auth.mcp_readable(tenant_id,owner_id,id,current_version))
);
CREATE POLICY version_channel ON public.record_versions AS RESTRICTIVE FOR SELECT USING (
    coalesce(nullif(current_setting('keeptabs.channel',true),''),'browser')='browser'
    OR (current_setting('keeptabs.channel',true)='mcp'
        AND auth.mcp_readable(tenant_id,owner_id,record_id,version))
);
CREATE POLICY record_channel_insert ON public.records AS RESTRICTIVE FOR INSERT WITH CHECK (
    coalesce(nullif(current_setting('keeptabs.channel',true),''),'browser')='browser');
CREATE POLICY record_channel_update ON public.records AS RESTRICTIVE FOR UPDATE USING (
    coalesce(nullif(current_setting('keeptabs.channel',true),''),'browser')='browser'
    OR (current_setting('keeptabs.channel',true)='mcp'
        AND auth.mcp_readable(tenant_id,owner_id,id,current_version))
) WITH CHECK (coalesce(nullif(current_setting('keeptabs.channel',true),''),'browser')='browser');
CREATE POLICY version_channel_insert ON public.record_versions AS RESTRICTIVE FOR INSERT WITH CHECK (
    coalesce(nullif(current_setting('keeptabs.channel',true),''),'browser')='browser');

CREATE FUNCTION auth.mcp_consent(client text, propose boolean, r uuid) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE t uuid; u uuid; result uuid;
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'browser' THEN RETURN NULL; END IF;
    t:=nullif(current_setting('keeptabs.tenant_id',true),'')::uuid;
    u:=nullif(current_setting('keeptabs.user_id',true),'')::uuid;
    IF NOT EXISTS(SELECT 1 FROM auth.mcp_policies WHERE tenant_id=t AND enabled AND (NOT propose OR allow_proposals))
       OR NOT EXISTS(SELECT 1 FROM auth.mcp_clients WHERE client_id=client AND enabled)
       OR NOT EXISTS(SELECT 1 FROM auth.users WHERE id=u AND workspace_id=t AND active)
       OR NOT EXISTS(SELECT 1 FROM public.workspaces WHERE id=t AND owner_id=u AND active)
       THEN RETURN NULL; END IF;
    -- Serialize reconsent. A new connection cannot silently recover old grants.
    PERFORM pg_advisory_xact_lock(hashtextextended(u::text,551204));
    UPDATE auth.mcp_connections SET revoked=true WHERE tenant_id=t AND owner_id=u AND client_id=client;
    INSERT INTO auth.mcp_connections(tenant_id,owner_id,client_id,allow_proposals)
        VALUES(t,u,client,propose) RETURNING id INTO result;
    INSERT INTO auth.events(actor_id,tenant_id,operation,request_id,actor_kind,connection_id)
        VALUES(u,t,'mcp.connection_consented',r,'user',result);
    RETURN result;
END;
$$;
CREATE FUNCTION auth.mcp_connections_for_browser()
RETURNS TABLE(id uuid,client_id text,allow_proposals boolean,revoked boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT c.id,c.client_id,c.allow_proposals,c.revoked FROM auth.mcp_connections c
    WHERE current_setting('keeptabs.channel',true)='browser'
      AND c.tenant_id::text=current_setting('keeptabs.tenant_id',true)
      AND c.owner_id::text=current_setting('keeptabs.user_id',true)
    ORDER BY c.revoked,c.created_at DESC LIMIT 20
$$;
CREATE FUNCTION auth.mcp_revoke(cid uuid,r uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE c auth.mcp_connections;
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'browser' THEN RETURN false; END IF;
    UPDATE auth.mcp_connections SET revoked=true WHERE id=cid
        AND tenant_id::text=current_setting('keeptabs.tenant_id',true)
        AND owner_id::text=current_setting('keeptabs.user_id',true) RETURNING * INTO c;
    IF c.id IS NULL THEN RETURN false; END IF;
    INSERT INTO auth.events(actor_id,tenant_id,operation,request_id,actor_kind,connection_id)
        VALUES(c.owner_id,c.tenant_id,'mcp.connection_revoked',r,'user',cid);
    RETURN true;
END;
$$;
CREATE FUNCTION auth.mcp_grant(cid uuid,rec uuid,v bigint,r uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE head public.records;
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'browser' THEN RETURN false; END IF;
    PERFORM 1 FROM auth.mcp_connections WHERE id=cid
        AND tenant_id::text=current_setting('keeptabs.tenant_id',true)
        AND owner_id::text=current_setting('keeptabs.user_id',true) AND NOT revoked FOR UPDATE;
    IF NOT FOUND THEN RETURN false; END IF;
    SELECT * INTO head FROM public.records WHERE id=rec AND deleted_at IS NULL
        AND tenant_id::text=current_setting('keeptabs.tenant_id',true)
        AND owner_id::text=current_setting('keeptabs.user_id',true) FOR SHARE;
    IF head.id IS NULL OR head.current_version IS DISTINCT FROM v OR NOT EXISTS(
        SELECT 1 FROM auth.mcp_connections c JOIN auth.mcp_policies p USING(tenant_id)
        JOIN auth.mcp_clients cl USING(client_id)
        WHERE c.id=cid AND c.tenant_id=head.tenant_id AND c.owner_id=head.owner_id
          AND NOT c.revoked AND p.enabled AND cl.enabled) THEN RETURN false; END IF;
    DELETE FROM auth.mcp_grants WHERE tenant_id=head.tenant_id AND owner_id=head.owner_id
        AND record_id=rec AND connection_id=cid AND version<>v;
    INSERT INTO auth.mcp_grants(tenant_id,owner_id,record_id,version,connection_id)
        VALUES(head.tenant_id,head.owner_id,rec,v,cid) ON CONFLICT DO NOTHING;
    INSERT INTO auth.events(actor_id,tenant_id,operation,request_id,actor_kind,connection_id,object_ids,object_versions)
        VALUES(head.owner_id,head.tenant_id,'mcp.version_disclosed',r,'user',cid,ARRAY[rec],ARRAY[v]);
    RETURN true;
END;
$$;
CREATE FUNCTION auth.mcp_ungrant(cid uuid,rec uuid,r uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE t uuid;u uuid;
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'browser' THEN RETURN false; END IF;
    t:=nullif(current_setting('keeptabs.tenant_id',true),'')::uuid;
    u:=nullif(current_setting('keeptabs.user_id',true),'')::uuid;
    DELETE FROM auth.mcp_grants WHERE tenant_id=t AND owner_id=u AND record_id=rec AND connection_id=cid;
    IF NOT FOUND THEN RETURN false; END IF;
    INSERT INTO auth.events(actor_id,tenant_id,operation,request_id,actor_kind,connection_id,object_ids)
        VALUES(u,t,'mcp.version_revoked',r,'user',cid,ARRAY[rec]);
    RETURN true;
END;
$$;

REVOKE ALL ON FUNCTION auth.resolve_mcp(text,text,text,bigint,text[],uuid,boolean),
    auth.mcp_readable(uuid,uuid,uuid,bigint),auth.mcp_consent(text,boolean,uuid),
    auth.mcp_connections_for_browser(),auth.mcp_revoke(uuid,uuid),
    auth.mcp_grant(uuid,uuid,bigint,uuid),auth.mcp_ungrant(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.resolve_mcp(text,text,text,bigint,text[],uuid,boolean),
    auth.mcp_readable(uuid,uuid,uuid,bigint),auth.mcp_consent(text,boolean,uuid),
    auth.mcp_connections_for_browser(),auth.mcp_revoke(uuid,uuid),
    auth.mcp_grant(uuid,uuid,bigint,uuid),auth.mcp_ungrant(uuid,uuid,uuid) TO keeptabs_runtime;
INSERT INTO auth.events(actor_kind,operation,request_id)
    VALUES('operator','mcp.schema_migrated',gen_random_uuid());

COMMENT ON COLUMN public.records.delivery_channel IS 'Base private browser default. Exact-version grants separately authorize delivery to one same-owner MCP connection.';
