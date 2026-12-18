REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA auth;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA auth REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

CREATE TABLE auth.users (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL UNIQUE,
    issuer text NOT NULL,
    subject text NOT NULL CHECK (length(subject) BETWEEN 1 AND 255),
    active boolean NOT NULL DEFAULT true,
    UNIQUE (issuer, subject)
);
CREATE TABLE public.workspaces (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL UNIQUE REFERENCES auth.users(id),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, owner_id)
);
CREATE TABLE public.audit_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL,
    actor_id uuid NOT NULL,
    operation text NOT NULL CHECK (operation IN ('workspace.provisioned')),
    request_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (tenant_id, actor_id) REFERENCES public.workspaces(id, owner_id)
);
CREATE TABLE auth.events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_id uuid REFERENCES auth.users(id),
    target_user_id uuid REFERENCES auth.users(id),
    actor_kind text NOT NULL DEFAULT 'anonymous'
        CHECK (actor_kind IN ('anonymous', 'user', 'operator')),
    database_actor name NOT NULL DEFAULT session_user,
    tenant_id uuid,
    operation text NOT NULL,
    request_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE auth.login_transactions (
    state_hash text PRIMARY KEY CHECK (length(state_hash) = 64),
    browser_hash text NOT NULL CHECK (length(browser_hash) = 64),
    nonce text NOT NULL,
    verifier text NOT NULL,
    expires_at timestamptz NOT NULL DEFAULT clock_timestamp() + interval '5 minutes'
);
CREATE TABLE auth.sessions (
    token_hash text PRIMARY KEY CHECK (length(token_hash) = 64),
    user_id uuid NOT NULL REFERENCES auth.users(id),
    tenant_id uuid NOT NULL,
    csrf_token text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL DEFAULT clock_timestamp() + interval '24 hours',
    revoked_at timestamptz,
    FOREIGN KEY (tenant_id, user_id) REFERENCES public.workspaces(id, owner_id)
);
CREATE INDEX sessions_user ON auth.sessions(user_id);
ALTER TABLE public.workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workspaces FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_private ON public.workspaces
    USING (id::text = current_setting('keeptabs.tenant_id', true)
           AND owner_id::text = current_setting('keeptabs.user_id', true))
    WITH CHECK (id::text = current_setting('keeptabs.tenant_id', true)
                AND owner_id::text = current_setting('keeptabs.user_id', true));
ALTER TABLE public.audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_events FORCE ROW LEVEL SECURITY;
CREATE POLICY audit_private ON public.audit_events
    USING (tenant_id::text = current_setting('keeptabs.tenant_id', true)
           AND actor_id::text = current_setting('keeptabs.user_id', true))
    WITH CHECK (tenant_id::text = current_setting('keeptabs.tenant_id', true)
                AND actor_id::text = current_setting('keeptabs.user_id', true));

-- SECURITY DEFINER is limited to credential lookup/provisioning. Every object
-- reference is qualified and callers cannot change the function search path.
CREATE FUNCTION auth.begin_login(s text, b text, n text, v text, r uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(551201);
    DELETE FROM auth.login_transactions WHERE expires_at <= clock_timestamp();
    IF (SELECT count(*) FROM auth.login_transactions) >= 100 THEN
        RETURN false;
    END IF;
    INSERT INTO auth.login_transactions(state_hash, browser_hash, nonce, verifier)
        VALUES (s, b, n, v);
    INSERT INTO auth.events(operation, request_id) VALUES ('login.started', r);
    RETURN true;
END;
$$;
CREATE FUNCTION auth.consume_login(s text, b text, r uuid)
RETURNS TABLE(nonce text, verifier text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE item auth.login_transactions;
BEGIN
    DELETE FROM auth.login_transactions WHERE state_hash = s AND browser_hash = b
        RETURNING * INTO item;
    IF item.state_hash IS NULL THEN RETURN; END IF;
    INSERT INTO auth.events(operation, request_id) VALUES ('login.consumed', r);
    IF item.expires_at <= clock_timestamp() THEN RETURN; END IF;
    nonce := item.nonce; verifier := item.verifier;
    RETURN NEXT;
END;
$$;
CREATE FUNCTION auth.create_session(i text, sub text, h text, csrf text, r uuid)
RETURNS TABLE(user_id uuid, tenant_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE u auth.users; w public.workspaces;
BEGIN
    PERFORM set_config('keeptabs.tenant_id', '', true);
    PERFORM set_config('keeptabs.user_id', '', true);
    SELECT * INTO u FROM auth.users WHERE issuer = i AND subject = sub FOR UPDATE;
    IF u.id IS NULL OR NOT u.active THEN RETURN; END IF;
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
    INSERT INTO auth.sessions(token_hash, user_id, tenant_id, csrf_token)
        VALUES (h, u.id, w.id, csrf);
    INSERT INTO auth.events(actor_kind, actor_id, tenant_id, operation, request_id)
        VALUES ('user', u.id, w.id, 'session.created', r);
    user_id := u.id; tenant_id := w.id;
    RETURN NEXT;
END;
$$;
CREATE FUNCTION auth.resolve_session(h text, touch boolean, r uuid)
RETURNS TABLE(user_id uuid, tenant_id uuid, csrf_token text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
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
    IF s.revoked_at IS NOT NULL OR s.expires_at <= clock_timestamp()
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
CREATE FUNCTION auth.revoke_session(h text, r uuid)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE s auth.sessions;
BEGIN
    UPDATE auth.sessions SET revoked_at = clock_timestamp()
        WHERE token_hash = h AND revoked_at IS NULL RETURNING * INTO s;
    IF s.token_hash IS NOT NULL THEN
        INSERT INTO auth.events(actor_kind, actor_id, tenant_id, operation, request_id)
            VALUES ('user', s.user_id, s.tenant_id, 'session.revoked', r);
    END IF;
END;
$$;
REVOKE ALL ON ALL TABLES IN SCHEMA auth FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA auth FROM PUBLIC;
GRANT USAGE ON SCHEMA public, auth TO keeptabs_runtime;
GRANT SELECT ON public.workspaces TO keeptabs_runtime;
GRANT SELECT ON public.audit_events TO keeptabs_runtime;
GRANT EXECUTE ON FUNCTION auth.begin_login(text,text,text,text,uuid),
    auth.consume_login(text,text,uuid), auth.create_session(text,text,text,text,uuid),
    auth.resolve_session(text,boolean,uuid), auth.revoke_session(text,uuid) TO keeptabs_runtime;
