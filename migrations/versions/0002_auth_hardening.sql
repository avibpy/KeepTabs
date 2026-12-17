ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER TABLE auth.login_transactions ADD COLUMN started_at timestamptz NOT NULL
    DEFAULT clock_timestamp();
ALTER TABLE auth.sessions ADD COLUMN reauthenticate_at timestamptz NOT NULL
    DEFAULT clock_timestamp();
-- Existing sessions lack a verified auth_time and must sign in again.
UPDATE auth.sessions SET reauthenticate_at = clock_timestamp();
INSERT INTO auth.events(actor_kind, operation, request_id)
    VALUES ('operator', 'sessions.freshness_policy_applied', gen_random_uuid());
DROP FUNCTION auth.consume_login(text,text,uuid);
DROP FUNCTION auth.create_session(text,text,text,text,uuid);
CREATE FUNCTION auth.consume_login(s text, b text, r uuid)
RETURNS TABLE(nonce text, verifier text, started_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE item auth.login_transactions;
BEGIN
    DELETE FROM auth.login_transactions WHERE state_hash = s AND browser_hash = b
        RETURNING * INTO item;
    IF item.state_hash IS NULL THEN RETURN; END IF;
    INSERT INTO auth.events(operation, request_id) VALUES ('login.consumed', r);
    IF item.expires_at <= clock_timestamp() THEN RETURN; END IF;
    nonce := item.nonce; verifier := item.verifier; started_at := item.started_at;
    RETURN NEXT;
END;
$$;
CREATE FUNCTION auth.create_session(i text, sub text, h text, csrf text, r uuid, a timestamptz)
RETURNS TABLE(user_id uuid, tenant_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE u auth.users; w public.workspaces;
BEGIN
    PERFORM set_config('keeptabs.tenant_id', '', true);
    PERFORM set_config('keeptabs.user_id', '', true);
    SELECT * INTO u FROM auth.users WHERE issuer = i AND subject = sub FOR NO KEY UPDATE;
    IF u.id IS NULL OR NOT u.active OR a IS NULL
       OR a > clock_timestamp() + interval '30 seconds'
       OR a + interval '15 minutes' <= clock_timestamp() THEN RETURN; END IF;
    PERFORM set_config('keeptabs.user_id', u.id::text, true);
    -- Enrollment binds the workspace; no caller supplies a tenant.
    PERFORM set_config('keeptabs.tenant_id', u.workspace_id::text, true);
    SELECT * INTO w FROM public.workspaces WHERE owner_id = u.id FOR SHARE;
    IF w.id IS NULL THEN
        INSERT INTO public.workspaces(id, owner_id) VALUES (u.workspace_id, u.id) RETURNING * INTO w;
        INSERT INTO public.audit_events(tenant_id, actor_id, operation, request_id)
            VALUES (w.id, u.id, 'workspace.provisioned', r);
    END IF;
    IF NOT w.active THEN RETURN; END IF;
    INSERT INTO auth.sessions(token_hash, user_id, tenant_id, csrf_token, reauthenticate_at)
        VALUES (h, u.id, w.id, csrf, LEAST(clock_timestamp() + interval '15 minutes',
                                           a + interval '15 minutes'));
    INSERT INTO auth.events(actor_kind, actor_id, tenant_id, operation, request_id)
        VALUES ('user', u.id, w.id, 'session.created', r);
    user_id := u.id; tenant_id := w.id;
    RETURN NEXT;
END;
$$;
CREATE OR REPLACE FUNCTION auth.resolve_session(h text, touch boolean, r uuid)
RETURNS TABLE(user_id uuid, tenant_id uuid, csrf_token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE s auth.sessions;
BEGIN
    PERFORM set_config('keeptabs.tenant_id', '', true);
    PERFORM set_config('keeptabs.user_id', '', true);
    SELECT * INTO s FROM auth.sessions WHERE token_hash = h;
    IF s.token_hash IS NULL THEN RETURN; END IF;
    -- Lock order matches account disablement: user, workspace, then session.
    PERFORM 1 FROM auth.users WHERE id = s.user_id AND active FOR SHARE;
    IF NOT FOUND THEN RETURN; END IF;
    PERFORM set_config('keeptabs.tenant_id', s.tenant_id::text, true);
    PERFORM set_config('keeptabs.user_id', s.user_id::text, true);
    PERFORM 1 FROM public.workspaces WHERE id = s.tenant_id AND owner_id = s.user_id
        AND active FOR SHARE;
    IF NOT FOUND THEN
        PERFORM set_config('keeptabs.tenant_id', '', true);
        PERFORM set_config('keeptabs.user_id', '', true);
        RETURN;
    END IF;
    SELECT * INTO s FROM auth.sessions WHERE token_hash = h FOR UPDATE;
    -- Expiry is measured after lock acquisition, not at transaction start.
    IF s.token_hash IS NULL OR s.revoked_at IS NOT NULL
       OR s.reauthenticate_at <= clock_timestamp() OR s.expires_at <= clock_timestamp()
       OR s.last_seen_at + interval '60 minutes' <= clock_timestamp() THEN
        PERFORM set_config('keeptabs.tenant_id', '', true);
        PERFORM set_config('keeptabs.user_id', '', true);
        RETURN;
    END IF;
    IF touch THEN
        UPDATE auth.sessions SET last_seen_at = clock_timestamp() WHERE token_hash = h;
        INSERT INTO auth.events(actor_kind, actor_id, tenant_id, operation, request_id)
            VALUES ('user', s.user_id, s.tenant_id, 'session.used', r);
    END IF;
    user_id := s.user_id; tenant_id := s.tenant_id; csrf_token := s.csrf_token;
    RETURN NEXT;
END;
$$;

CREATE TABLE auth.request_limits (
    source_hash text NOT NULL,
    operation text NOT NULL,
    bucket bigint NOT NULL,
    requests integer NOT NULL,
    PRIMARY KEY(source_hash, operation, bucket)
);
CREATE FUNCTION auth.allow_request(s text, op text, r uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE changed integer; bucket_id bigint;
BEGIN
    bucket_id := floor(extract(epoch FROM clock_timestamp()) / 60);
    DELETE FROM auth.request_limits WHERE bucket < bucket_id - 1;
    INSERT INTO auth.request_limits VALUES(s, op, bucket_id, 1)
        ON CONFLICT (source_hash, operation, bucket) DO UPDATE
        SET requests = auth.request_limits.requests + 1
        WHERE auth.request_limits.requests < 12;
    GET DIAGNOSTICS changed = ROW_COUNT;
    IF changed = 0 THEN RETURN false; END IF;
    INSERT INTO auth.events(operation, request_id) VALUES ('request.rate_allowed', r);
    RETURN true;
END;
$$;
REVOKE ALL ON FUNCTION auth.consume_login(text,text,uuid),
    auth.create_session(text,text,text,text,uuid,timestamptz),
    auth.allow_request(text,text,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.consume_login(text,text,uuid),
    auth.create_session(text,text,text,text,uuid,timestamptz),
    auth.allow_request(text,text,uuid) TO keeptabs_runtime;
-- Explicit search paths also apply to pre-existing definer functions.
ALTER FUNCTION auth.begin_login(text,text,text,text,uuid) SET search_path = pg_catalog, pg_temp;
ALTER FUNCTION auth.revoke_session(text,uuid) SET search_path = pg_catalog, pg_temp;
CREATE OR REPLACE FUNCTION auth.begin_login(s text, b text, n text, v text, r uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(551201);
    DELETE FROM auth.login_transactions WHERE expires_at <= clock_timestamp();
    IF (SELECT count(*) FROM auth.login_transactions) >= 1000 THEN
        RETURN false;
    END IF;
    INSERT INTO auth.login_transactions(state_hash, browser_hash, nonce, verifier)
        VALUES (s, b, n, v);
    INSERT INTO auth.events(operation, request_id) VALUES ('login.started', r);
    RETURN true;
END;
$$;
