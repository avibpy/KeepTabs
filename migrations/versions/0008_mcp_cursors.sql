CREATE TABLE auth.mcp_cursors(
    token_hash text PRIMARY KEY CHECK(length(token_hash)=64),
    connection_id uuid NOT NULL,
    query_hash text NOT NULL CHECK(length(query_hash)=64),
    anchor_id uuid NOT NULL,
    expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '5 minutes'
);
CREATE FUNCTION auth.mcp_cursor(h text,q text,a uuid) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE cid uuid; answer uuid;
BEGIN
    IF current_setting('keeptabs.channel',true) IS DISTINCT FROM 'mcp' THEN RETURN NULL; END IF;
    cid:=nullif(current_setting('keeptabs.connection_id',true),'')::uuid;
    IF cid IS NULL THEN RETURN NULL; END IF;
    DELETE FROM auth.mcp_cursors WHERE connection_id=cid AND expires_at<=clock_timestamp();
    IF a IS NULL THEN
        SELECT anchor_id INTO answer FROM auth.mcp_cursors WHERE token_hash=h AND query_hash=q
            AND connection_id=cid AND expires_at>clock_timestamp();
        RETURN answer;
    END IF;
    IF (SELECT count(*) FROM auth.mcp_cursors WHERE connection_id=cid)>=100 THEN RETURN NULL; END IF;
    INSERT INTO auth.mcp_cursors(token_hash,connection_id,query_hash,anchor_id) VALUES(h,cid,q,a);
    RETURN a;
END;
$$;
REVOKE ALL ON FUNCTION auth.mcp_cursor(text,text,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.mcp_cursor(text,text,uuid) TO keeptabs_runtime;
