--
-- PostgreSQL database dump
--

\restrict jZIhWczgD6yaMfM999a5hb6JI0bQF2IqfaG9BO1FFzSHPLCf92RZVRktauSVYjN

-- Dumped from database version 17.12
-- Dumped by pg_dump version 17.12

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: auth; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA auth;


--
-- Name: extensions; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA extensions;


--
-- Name: private; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA private;


--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA public;


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS 'standard public schema';


--
-- Name: storage; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA storage;


--
-- Name: vault; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA vault;


--
-- Name: aal_level; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.aal_level AS ENUM (
    'aal1',
    'aal2',
    'aal3'
);


--
-- Name: code_challenge_method; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.code_challenge_method AS ENUM (
    's256',
    'plain'
);


--
-- Name: factor_status; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.factor_status AS ENUM (
    'unverified',
    'verified'
);


--
-- Name: factor_type; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.factor_type AS ENUM (
    'totp',
    'webauthn',
    'phone',
    'recovery_code'
);


--
-- Name: oauth_authorization_status; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.oauth_authorization_status AS ENUM (
    'pending',
    'approved',
    'denied',
    'expired'
);


--
-- Name: oauth_client_type; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.oauth_client_type AS ENUM (
    'public',
    'confidential'
);


--
-- Name: oauth_registration_type; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.oauth_registration_type AS ENUM (
    'dynamic',
    'manual'
);


--
-- Name: oauth_response_type; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.oauth_response_type AS ENUM (
    'code'
);


--
-- Name: one_time_token_type; Type: TYPE; Schema: auth; Owner: -
--

CREATE TYPE auth.one_time_token_type AS ENUM (
    'confirmation_token',
    'reauthentication_token',
    'recovery_token',
    'email_change_token_new',
    'email_change_token_current',
    'phone_change_token'
);


--
-- Name: buckettype; Type: TYPE; Schema: storage; Owner: -
--

CREATE TYPE storage.buckettype AS ENUM (
    'STANDARD',
    'ANALYTICS',
    'VECTOR'
);


--
-- Name: email(); Type: FUNCTION; Schema: auth; Owner: -
--

CREATE FUNCTION auth.email() RETURNS text
    LANGUAGE sql STABLE
    AS $$
  select 
  coalesce(
    nullif(current_setting('request.jwt.claim.email', true), ''),
    (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'email')
  )::text
$$;


--
-- Name: FUNCTION email(); Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON FUNCTION auth.email() IS 'Deprecated. Use auth.jwt() -> ''email'' instead.';


--
-- Name: jwt(); Type: FUNCTION; Schema: auth; Owner: -
--

CREATE FUNCTION auth.jwt() RETURNS jsonb
    LANGUAGE sql STABLE
    AS $$
  select 
    coalesce(
        nullif(current_setting('request.jwt.claim', true), ''),
        nullif(current_setting('request.jwt.claims', true), '')
    )::jsonb
$$;


--
-- Name: role(); Type: FUNCTION; Schema: auth; Owner: -
--

CREATE FUNCTION auth.role() RETURNS text
    LANGUAGE sql STABLE
    AS $$
  select 
  coalesce(
    nullif(current_setting('request.jwt.claim.role', true), ''),
    (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'role')
  )::text
$$;


--
-- Name: FUNCTION role(); Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON FUNCTION auth.role() IS 'Deprecated. Use auth.jwt() -> ''role'' instead.';


--
-- Name: uid(); Type: FUNCTION; Schema: auth; Owner: -
--

CREATE FUNCTION auth.uid() RETURNS uuid
    LANGUAGE sql STABLE
    AS $$
  select 
  coalesce(
    nullif(current_setting('request.jwt.claim.sub', true), ''),
    (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')
  )::uuid
$$;


--
-- Name: FUNCTION uid(); Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON FUNCTION auth.uid() IS 'Deprecated. Use auth.jwt() -> ''sub'' instead.';


--
-- Name: grant_pg_cron_access(); Type: FUNCTION; Schema: extensions; Owner: -
--

CREATE FUNCTION extensions.grant_pg_cron_access() RETURNS event_trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
BEGIN
  IF EXISTS (
    SELECT
    FROM pg_event_trigger_ddl_commands() AS ev
    JOIN pg_extension AS ext
    ON ev.objid = ext.oid
    WHERE ext.extname = 'pg_cron'
  )
  THEN
    grant usage on schema cron to postgres with grant option;

    alter default privileges in schema cron grant all on tables to postgres with grant option;
    alter default privileges in schema cron grant all on functions to postgres with grant option;
    alter default privileges in schema cron grant all on sequences to postgres with grant option;

    alter default privileges for user supabase_admin in schema cron grant all
        on sequences to postgres with grant option;
    alter default privileges for user supabase_admin in schema cron grant all
        on tables to postgres with grant option;
    alter default privileges for user supabase_admin in schema cron grant all
        on functions to postgres with grant option;

    grant all privileges on all tables in schema cron to postgres with grant option;
    revoke all on table cron.job from postgres;
    grant select on table cron.job to postgres with grant option;
    revoke trigger on cron.job_run_details from postgres;
  END IF;
END;
$$;


--
-- Name: FUNCTION grant_pg_cron_access(); Type: COMMENT; Schema: extensions; Owner: -
--

COMMENT ON FUNCTION extensions.grant_pg_cron_access() IS 'Grants access to pg_cron';


--
-- Name: grant_pg_graphql_access(); Type: FUNCTION; Schema: extensions; Owner: -
--

CREATE FUNCTION extensions.grant_pg_graphql_access() RETURNS event_trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $_$
begin
    if not exists (
        select 1
        from pg_catalog.pg_event_trigger_ddl_commands() ev
        join pg_catalog.pg_extension e on ev.objid = e.oid
        where e.extname = 'pg_graphql'
    ) then
        return;
    end if;

    drop function if exists graphql_public.graphql;
    create or replace function graphql_public.graphql(
        "operationName" text default null,
        query text default null,
        variables jsonb default null,
        extensions jsonb default null
    )
        returns jsonb
        language sql
    as $$
        select graphql.resolve(
            query := query,
            variables := coalesce(variables, '{}'),
            "operationName" := "operationName",
            extensions := extensions
        );
    $$;

    -- Attach the wrapper to the extension so DROP EXTENSION cascades to it,
    -- which in turn triggers set_graphql_placeholder to reinstall the "not enabled" stub.
    alter extension pg_graphql add function graphql_public.graphql(text, text, jsonb, jsonb);

    grant usage on schema graphql to postgres, anon, authenticated, service_role;
    grant execute on function graphql.resolve to postgres, anon, authenticated, service_role;
    grant usage on schema graphql to postgres with grant option;
    grant usage on schema graphql_public to postgres with grant option;
end;
$_$;


--
-- Name: FUNCTION grant_pg_graphql_access(); Type: COMMENT; Schema: extensions; Owner: -
--

COMMENT ON FUNCTION extensions.grant_pg_graphql_access() IS 'Grants access to pg_graphql';


--
-- Name: grant_pg_net_access(); Type: FUNCTION; Schema: extensions; Owner: -
--

CREATE FUNCTION extensions.grant_pg_net_access() RETURNS event_trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM pg_event_trigger_ddl_commands() AS ev
    JOIN pg_extension AS ext
    ON ev.objid = ext.oid
    WHERE ext.extname = 'pg_net'
  )
  THEN
    IF NOT EXISTS (
      SELECT 1
      FROM pg_roles
      WHERE rolname = 'supabase_functions_admin'
    )
    THEN
      CREATE USER supabase_functions_admin NOINHERIT CREATEROLE LOGIN NOREPLICATION;
    END IF;

    GRANT USAGE ON SCHEMA net TO supabase_functions_admin, postgres, anon, authenticated, service_role;

    IF EXISTS (
      SELECT FROM pg_extension
      WHERE extname = 'pg_net'
      -- all versions in use on existing projects as of 2025-02-20
      -- version 0.12.0 onwards don't need these applied
      AND extversion IN ('0.2', '0.6', '0.7', '0.7.1', '0.8.0', '0.10.0', '0.11.0')
    ) THEN
      ALTER function net.http_get(url text, params jsonb, headers jsonb, timeout_milliseconds integer) SECURITY DEFINER;
      ALTER function net.http_post(url text, body jsonb, params jsonb, headers jsonb, timeout_milliseconds integer) SECURITY DEFINER;

      ALTER function net.http_get(url text, params jsonb, headers jsonb, timeout_milliseconds integer) SET search_path = net;
      ALTER function net.http_post(url text, body jsonb, params jsonb, headers jsonb, timeout_milliseconds integer) SET search_path = net;

      REVOKE ALL ON FUNCTION net.http_get(url text, params jsonb, headers jsonb, timeout_milliseconds integer) FROM PUBLIC;
      REVOKE ALL ON FUNCTION net.http_post(url text, body jsonb, params jsonb, headers jsonb, timeout_milliseconds integer) FROM PUBLIC;

      GRANT EXECUTE ON FUNCTION net.http_get(url text, params jsonb, headers jsonb, timeout_milliseconds integer) TO supabase_functions_admin, postgres, anon, authenticated, service_role;
      GRANT EXECUTE ON FUNCTION net.http_post(url text, body jsonb, params jsonb, headers jsonb, timeout_milliseconds integer) TO supabase_functions_admin, postgres, anon, authenticated, service_role;
    END IF;
  END IF;
END;
$$;


--
-- Name: FUNCTION grant_pg_net_access(); Type: COMMENT; Schema: extensions; Owner: -
--

COMMENT ON FUNCTION extensions.grant_pg_net_access() IS 'Grants access to pg_net';


--
-- Name: pgrst_ddl_watch(); Type: FUNCTION; Schema: extensions; Owner: -
--

CREATE FUNCTION extensions.pgrst_ddl_watch() RETURNS event_trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
DECLARE
  cmd record;
  obj_schema text;
BEGIN
  FOR cmd IN SELECT * FROM pg_event_trigger_ddl_commands()
  LOOP
    -- triggers and rules have no schema of their own (schema_name is NULL),
    -- so use the schema of the table they belong to
    obj_schema := CASE
      WHEN cmd.object_type IN ('trigger', 'rule')
        THEN (pg_identify_object_as_address(cmd.classid, cmd.objid, cmd.objsubid)).object_names[1]
      ELSE cmd.schema_name
    END;

    IF cmd.command_tag IN (
      'CREATE SCHEMA', 'ALTER SCHEMA'
    , 'CREATE TABLE', 'CREATE TABLE AS', 'SELECT INTO', 'ALTER TABLE'
    , 'CREATE FOREIGN TABLE', 'ALTER FOREIGN TABLE'
    , 'CREATE VIEW', 'ALTER VIEW'
    , 'CREATE MATERIALIZED VIEW', 'ALTER MATERIALIZED VIEW'
    , 'CREATE FUNCTION', 'ALTER FUNCTION'
    , 'CREATE TRIGGER'
    , 'CREATE TYPE', 'ALTER TYPE'
    , 'CREATE RULE'
    , 'COMMENT'
    )
    -- don't notify in case of CREATE TEMP table or other objects created on pg_temp
    -- also exclude any objects inside Supabase schemas
    AND COALESCE(obj_schema, '') NOT IN ('pg_temp', 'auth', 'realtime', '_realtime', 'storage')
    THEN
      NOTIFY pgrst, 'reload schema';
    END IF;
  END LOOP;
END; $$;


--
-- Name: pgrst_drop_watch(); Type: FUNCTION; Schema: extensions; Owner: -
--

CREATE FUNCTION extensions.pgrst_drop_watch() RETURNS event_trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
DECLARE
  obj record;
  obj_schema text;
BEGIN
  FOR obj IN SELECT * FROM pg_event_trigger_dropped_objects()
  LOOP
    -- triggers and rules have no schema of their own (schema_name is NULL),
    -- so use the schema of the table they belonged to
    obj_schema := CASE
      WHEN obj.object_type IN ('trigger', 'rule') THEN obj.address_names[1]
      ELSE obj.schema_name
    END;

    IF obj.object_type IN (
      'schema'
    , 'table'
    , 'foreign table'
    , 'view'
    , 'materialized view'
    , 'function'
    , 'trigger'
    , 'type'
    , 'rule'
    )
    AND obj.is_temporary IS false -- no pg_temp objects
    -- also exclude any objects inside Supabase schemas
    AND COALESCE(obj_schema, '') NOT IN ('pg_temp', 'auth', 'realtime', '_realtime', 'storage')
    THEN
      NOTIFY pgrst, 'reload schema';
    END IF;
  END LOOP;
END; $$;


--
-- Name: set_graphql_placeholder(); Type: FUNCTION; Schema: extensions; Owner: -
--

CREATE FUNCTION extensions.set_graphql_placeholder() RETURNS event_trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $_$
    DECLARE
    graphql_is_dropped bool;
    BEGIN
    graphql_is_dropped = (
        SELECT ev.schema_name = 'graphql_public'
        FROM pg_event_trigger_dropped_objects() AS ev
        WHERE ev.schema_name = 'graphql_public'
    );

    IF graphql_is_dropped
    THEN
        create or replace function graphql_public.graphql(
            "operationName" text default null,
            query text default null,
            variables jsonb default null,
            extensions jsonb default null
        )
            returns jsonb
            language plpgsql
            set search_path to ''
        as $$
            DECLARE
                server_version float;
            BEGIN
                server_version = (SELECT (SPLIT_PART((select version()), ' ', 2))::float);

                IF server_version >= 14 THEN
                    RETURN jsonb_build_object(
                        'errors', jsonb_build_array(
                            jsonb_build_object(
                                'message', 'pg_graphql extension is not enabled.'
                            )
                        )
                    );
                ELSE
                    RETURN jsonb_build_object(
                        'errors', jsonb_build_array(
                            jsonb_build_object(
                                'message', 'pg_graphql is only available on projects running Postgres 14 onwards.'
                            )
                        )
                    );
                END IF;
            END;
        $$;
    END IF;

    END;
$_$;


--
-- Name: FUNCTION set_graphql_placeholder(); Type: COMMENT; Schema: extensions; Owner: -
--

COMMENT ON FUNCTION extensions.set_graphql_placeholder() IS 'Reintroduces placeholder function for graphql_public.graphql';


--
-- Name: admin_enqueue_balance_adjustment_v1(uuid, numeric, text, uuid); Type: FUNCTION; Schema: private; Owner: -
--

CREATE FUNCTION private.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_admin_id uuid := auth.uid();
    v_admin_role text;
    v_account public.trading_accounts%ROWTYPE;
    v_existing_event public.financial_events%ROWTYPE;
    v_apply_result jsonb;
BEGIN
    IF v_admin_id IS NULL OR p_user_id IS NULL OR p_request_id IS NULL
       OR p_delta IS NULL OR p_delta::text IN ('NaN','Infinity','-Infinity')
       OR p_delta=0
       OR pg_catalog.length(pg_catalog.btrim(COALESCE(p_reason,''))) < 3 THEN
        RAISE EXCEPTION 'Balance adjustment parameters are invalid';
    END IF;

    SELECT role INTO v_admin_role FROM public.profiles
    WHERE id=v_admin_id AND is_active=true;
    IF v_admin_role IS NULL OR v_admin_role <> 'admin' THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

    SELECT * INTO v_existing_event FROM public.financial_events
    WHERE request_id=p_request_id;
    IF FOUND THEN
        IF v_existing_event.status='completed'
           AND v_existing_event.user_id=p_user_id
           AND v_existing_event.event_type='balance_adjustment'
           AND v_existing_event.requested_by=v_admin_id
           AND v_existing_event.payload=jsonb_build_object(
               'delta',p_delta,'reason',pg_catalog.btrim(p_reason)
           ) THEN
            RETURN v_existing_event.result || pg_catalog.jsonb_build_object('status','completed','idempotent',true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different balance adjustment data';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=p_user_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Trading account does not exist';
    END IF;

    INSERT INTO public.financial_events(
        request_id,user_id,event_type,payload,status,attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,p_user_id,'balance_adjustment',
        jsonb_build_object('delta',p_delta,'reason',pg_catalog.btrim(p_reason)),
        'pending',0,10,v_admin_id
    );

    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN v_apply_result || pg_catalog.jsonb_build_object('status','completed');
END;
$$;


--
-- Name: admin_retry_failed_financial_event_v1(uuid); Type: FUNCTION; Schema: private; Owner: -
--

CREATE FUNCTION private.admin_retry_failed_financial_event_v1(p_request_id uuid) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_admin_id uuid := auth.uid();
    v_role text;
    v_event public.financial_events%ROWTYPE;
    v_tx public.transactions%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_apply_result jsonb;
BEGIN
    IF v_admin_id IS NULL OR p_request_id IS NULL THEN
        RAISE EXCEPTION 'Admin retry parameters are invalid';
    END IF;

    SELECT role INTO v_role FROM public.profiles
    WHERE id=v_admin_id AND is_active=true;
    IF v_role IS NULL OR v_role <> 'admin' THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

    -- For withdrawal rejection retries, preserve the same Account -> Transaction
    -- -> Event lock order as admin review and Engine completion.
    SELECT * INTO v_event FROM public.financial_events
    WHERE request_id=p_request_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event does not exist';
    END IF;
    IF v_event.status='completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('status','completed','idempotent',true);
    END IF;
    IF v_event.status <> 'failed' THEN
        RAISE EXCEPTION 'Only failed financial events can be retried';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_event.user_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial trading account is unavailable';
    END IF;

    IF v_event.event_type IN ('withdrawal_request','withdrawal_rejection') THEN
        SELECT * INTO v_tx FROM public.transactions
        WHERE id=v_event.transaction_id;
        IF NOT FOUND OR v_tx.type <> 'withdraw' OR v_tx.status <> 'pending' THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting processing';
        END IF;
        IF v_event.event_type='withdrawal_rejection'
           AND (v_tx.applied_at IS NULL OR v_tx.refunded_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting rejection';
        END IF;
        IF v_event.event_type='withdrawal_request'
           AND (v_tx.applied_at IS NOT NULL OR v_tx.refunded_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Withdrawal request has already been applied';
        END IF;

        IF v_tx.user_id <> v_event.user_id THEN
            RAISE EXCEPTION 'Withdrawal transaction identity is invalid';
        END IF;

        IF EXISTS (
            SELECT 1 FROM public.orders
            WHERE account_id=v_account.id AND user_id=v_tx.user_id
              AND status IN ('open','pending')
        ) THEN
            RAISE EXCEPTION 'A withdrawal can be processed only when the account has no open positions or pending orders.';
        END IF;
        IF EXISTS (
            SELECT 1 FROM public.order_events
            WHERE user_id=v_tx.user_id AND event_type='place_order' AND status='pending'
        ) THEN
            RAISE EXCEPTION 'A pending order request must finish before withdrawal processing';
        END IF;
        IF v_event.event_type='withdrawal_request'
           AND (
               v_account.used_margin <> 0
               OR v_account.pending_margin <> 0
               OR v_account.floating_pnl <> 0
               OR v_tx.amount > v_account.balance
           ) THEN
            RAISE EXCEPTION 'Withdrawal request no longer meets balance and flat-account requirements';
        END IF;

        SELECT * INTO v_tx FROM public.transactions
        WHERE id=v_event.transaction_id FOR UPDATE;
        IF NOT FOUND OR v_tx.status <> 'pending' THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting processing';
        END IF;
        IF v_event.event_type='withdrawal_rejection'
           AND (v_tx.applied_at IS NULL OR v_tx.refunded_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting rejection';
        END IF;
        IF v_event.event_type='withdrawal_request'
           AND (v_tx.applied_at IS NOT NULL OR v_tx.refunded_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Withdrawal request has already been applied';
        END IF;
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE id=v_event.id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event does not exist';
    END IF;
    IF v_event.status='completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('status','completed','idempotent',true);
    END IF;
    IF v_event.status <> 'failed' THEN
        RAISE EXCEPTION 'Only failed financial events can be retried';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_event.user_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial trading account is unavailable';
    END IF;

    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN v_apply_result || pg_catalog.jsonb_build_object(
        'status','completed','retried_by',v_admin_id,'idempotent',false
    );
END;
$$;


--
-- Name: admin_review_transaction_v1(uuid, text, uuid, text); Type: FUNCTION; Schema: private; Owner: -
--

CREATE FUNCTION private.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text DEFAULT NULL::text) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_admin_id uuid := auth.uid();
    v_admin_role text;
    v_tx public.transactions%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_event_type text;
    v_payload jsonb;
    v_apply_result jsonb;
    v_existing_event public.financial_events%ROWTYPE;
BEGIN
    IF v_admin_id IS NULL OR p_transaction_id IS NULL OR p_request_id IS NULL
       OR p_decision IS NULL OR p_decision NOT IN ('approve','reject') THEN
        RAISE EXCEPTION 'Admin review parameters are invalid';
    END IF;

    SELECT role INTO v_admin_role FROM public.profiles
    WHERE id=v_admin_id AND is_active=true;
    IF v_admin_role IS NULL OR v_admin_role <> 'admin' THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

    -- An exact replay returns the committed Supabase result.
    SELECT * INTO v_existing_event FROM public.financial_events
    WHERE request_id=p_request_id;
    IF FOUND THEN
        IF v_existing_event.status='completed'
           AND v_existing_event.transaction_id=p_transaction_id
           AND v_existing_event.requested_by=v_admin_id
           AND v_existing_event.payload->>'decision'=p_decision
           AND v_existing_event.payload->>'admin_note' IS NOT DISTINCT FROM p_admin_note THEN
            RETURN v_existing_event.result || pg_catalog.jsonb_build_object('status','completed','idempotent',true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different transaction review data';
    END IF;

    -- Lock order is Account -> Transaction -> Financial Event.
    SELECT * INTO v_tx FROM public.transactions
    WHERE id=p_transaction_id;
    IF NOT FOUND OR v_tx.status <> 'pending' THEN
        RAISE EXCEPTION 'Transaction is not awaiting review';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_tx.user_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Transaction trading account is unavailable';
    END IF;

    SELECT * INTO v_tx FROM public.transactions
    WHERE id=p_transaction_id FOR UPDATE;
    IF NOT FOUND OR v_tx.status <> 'pending' THEN
        RAISE EXCEPTION 'Transaction is not awaiting review';
    END IF;

    IF v_tx.type='withdraw' AND v_tx.applied_at IS NULL THEN
        RAISE EXCEPTION 'Withdrawal debit must be applied before admin review';
    END IF;

    IF v_tx.type='withdraw' AND p_decision='reject' AND EXISTS (
        SELECT 1 FROM public.orders
        WHERE account_id=v_account.id AND user_id=v_tx.user_id
          AND status IN ('open','pending')
    ) THEN
        RAISE EXCEPTION 'A withdrawal can be rejected only when the account has no open positions or pending orders.';
    END IF;
    IF v_tx.type='withdraw' AND p_decision='reject' AND EXISTS (
        SELECT 1 FROM public.order_events
        WHERE user_id=v_tx.user_id AND event_type='place_order' AND status='pending'
    ) THEN
        RAISE EXCEPTION 'A pending order request must finish before withdrawal rejection';
    END IF;

    IF v_tx.type='deposit' THEN
        v_event_type := CASE WHEN p_decision='approve'
            THEN 'deposit_approval' ELSE 'deposit_rejection' END;
    ELSE
        v_event_type := CASE WHEN p_decision='approve'
            THEN 'withdrawal_approval' ELSE 'withdrawal_rejection' END;
    END IF;

    v_payload := jsonb_build_object(
        'amount',v_tx.amount,'decision',p_decision,
        'admin_note',p_admin_note,'transaction_type',v_tx.type
    );

    INSERT INTO public.financial_events(
        request_id,user_id,transaction_id,event_type,payload,status,
        attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,v_tx.user_id,v_tx.id,v_event_type,v_payload,
        'pending',0,10,v_admin_id
    );

    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN v_apply_result || pg_catalog.jsonb_build_object('status','completed');
END;
$$;


--
-- Name: apply_financial_event_now_v1(uuid, bigint); Type: FUNCTION; Schema: private; Owner: -
--

CREATE FUNCTION private.apply_financial_event_now_v1(p_request_id uuid, p_expected_account_version bigint) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
BEGIN
    IF p_request_id IS NULL OR p_expected_account_version IS NULL
       OR p_expected_account_version < 1 THEN
        RAISE EXCEPTION 'Financial apply parameters are invalid';
    END IF;

    UPDATE public.financial_events
    SET status='processing',
        attempts=1,
        max_attempts=10,
        worker_id='supabase-direct',
        locked_at=pg_catalog.now(),
        lease_expires_at=pg_catalog.now()+interval '5 minutes',
        last_attempt_at=pg_catalog.now(),
        last_error=NULL,
        updated_at=pg_catalog.now()
    WHERE request_id=p_request_id AND status IN ('pending','failed');

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event is not available for direct processing';
    END IF;

    RETURN public.engine_apply_financial_event_v1(
        p_request_id,'supabase-direct',p_expected_account_version,NULL
    );
END;
$$;


--
-- Name: is_active_management_viewer_v1(); Type: FUNCTION; Schema: private; Owner: -
--

CREATE FUNCTION private.is_active_management_viewer_v1() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    SET row_security TO 'off'
    AS $$
  SELECT EXISTS (
    SELECT 1
    FROM public.profiles AS p
    WHERE p.id = auth.uid()
      AND p.is_active = true
      AND p.role IN ('admin', 'deputy')
  );
$$;


--
-- Name: request_deposit_v1(uuid, numeric, uuid, text); Type: FUNCTION; Schema: private; Owner: -
--

CREATE FUNCTION private.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_user_id uuid := auth.uid();
    v_profile public.profiles%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_wallet public.wallets%ROWTYPE;
    v_transaction_id uuid := gen_random_uuid();
    v_existing public.transactions%ROWTYPE;
BEGIN
    IF v_user_id IS NULL OR p_request_id IS NULL OR p_amount IS NULL
       OR p_amount::text IN ('NaN','Infinity','-Infinity')
       OR p_amount <= 0 OR p_wallet_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(COALESCE(p_transaction_hash,''))) < 8 THEN
        RAISE EXCEPTION 'Deposit request parameters are invalid';
    END IF;

    SELECT * INTO v_profile FROM public.profiles WHERE id=v_user_id;
    IF NOT FOUND OR NOT v_profile.is_active THEN
        RAISE EXCEPTION 'User profile is unavailable';
    END IF;
    IF v_profile.role = 'deputy' THEN
        RAISE EXCEPTION 'Deputy role is read-only';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts WHERE user_id=v_user_id;
    IF NOT FOUND OR NOT v_account.is_active THEN
        RAISE EXCEPTION 'Trading account is unavailable';
    END IF;

    SELECT * INTO v_existing FROM public.transactions
    WHERE balance_request_id=p_request_id;
    IF FOUND THEN
        IF v_existing.user_id=v_user_id AND v_existing.type='deposit'
           AND v_existing.amount=p_amount AND v_existing.wallet_id=p_wallet_id
           AND v_existing.transaction_hash=pg_catalog.btrim(p_transaction_hash) THEN
            RETURN jsonb_build_object('transaction_id',v_existing.id,'status',v_existing.status,'idempotent',true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different deposit data';
    END IF;

    SELECT * INTO v_wallet FROM public.wallets
    WHERE id=p_wallet_id AND is_active=true;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Deposit wallet is unavailable';
    END IF;

    INSERT INTO public.transactions(
        id,user_id,user_email,type,amount,balance_at_request,currency,network,
        status,description,transaction_hash,deposit_wallet_address,
        balance_request_id,wallet_id
    ) VALUES (
        v_transaction_id,v_user_id,COALESCE(v_profile.email,''),
        'deposit',p_amount,v_account.balance,'USDT',v_wallet.network,
        'pending','Deposit request',pg_catalog.btrim(p_transaction_hash),
        v_wallet.wallet_address,p_request_id,v_wallet.id
    );

    RETURN jsonb_build_object(
        'transaction_id',v_transaction_id,'request_id',p_request_id,
        'status','pending','idempotent',false
    );
END;
$$;


--
-- Name: request_withdrawal_v1(uuid, numeric, text, text); Type: FUNCTION; Schema: private; Owner: -
--

CREATE FUNCTION private.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_user_id uuid := auth.uid();
    v_profile public.profiles%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_transaction_id uuid := gen_random_uuid();
    v_existing public.transactions%ROWTYPE;
    v_apply_result jsonb;
BEGIN
    IF v_user_id IS NULL OR p_request_id IS NULL OR p_amount IS NULL
       OR p_amount::text IN ('NaN','Infinity','-Infinity')
       OR p_amount <= 0 OR p_network IS NULL
       OR p_network NOT IN ('TRC20','BEP20')
       OR pg_catalog.length(pg_catalog.btrim(COALESCE(p_destination_address,''))) < 8 THEN
        RAISE EXCEPTION 'Withdrawal request parameters are invalid';
    END IF;

    SELECT * INTO v_profile FROM public.profiles WHERE id=v_user_id;
    IF NOT FOUND OR NOT v_profile.is_active THEN
        RAISE EXCEPTION 'User profile is unavailable';
    END IF;
    IF v_profile.role = 'deputy' THEN
        RAISE EXCEPTION 'Deputy role is read-only';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_user_id FOR UPDATE;
    IF NOT FOUND OR NOT v_account.is_active THEN
        RAISE EXCEPTION 'Trading account is unavailable for withdrawal';
    END IF;

    -- Idempotency is checked before current-balance validation because the
    -- original request may already have been applied by the Engine.
    SELECT * INTO v_existing FROM public.transactions
    WHERE balance_request_id=p_request_id;
    IF FOUND THEN
        IF v_existing.user_id=v_user_id AND v_existing.type='withdraw'
           AND v_existing.amount=p_amount AND v_existing.network=p_network
           AND v_existing.destination_address=pg_catalog.btrim(p_destination_address) THEN
            RETURN jsonb_build_object('transaction_id',v_existing.id,'status',v_existing.status,'idempotent',true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different withdrawal data';
    END IF;

    -- The account row lock serializes this check with order-intent registration
    -- and Engine order synchronization.
    IF EXISTS (
        SELECT 1 FROM public.order_events
        WHERE user_id=v_user_id AND event_type='place_order' AND status='pending'
    ) THEN
        RAISE EXCEPTION 'A pending order request must finish before submitting a withdrawal request';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.orders
        WHERE account_id=v_account.id AND user_id=v_user_id
          AND status IN ('open','pending')
    ) THEN
        RAISE EXCEPTION 'Close all open positions and pending orders before submitting a withdrawal request.';
    END IF;
    IF v_account.used_margin <> 0 OR v_account.pending_margin <> 0
       OR v_account.floating_pnl <> 0 THEN
        RAISE EXCEPTION 'A withdrawal request requires an account with no open positions or pending orders.';
    END IF;

    IF p_amount > v_account.balance THEN
        RAISE EXCEPTION 'Withdrawal amount exceeds current account balance';
    END IF;

    INSERT INTO public.transactions(
        id,user_id,user_email,type,amount,balance_at_request,currency,network,
        status,description,destination_address,balance_request_id
    ) VALUES (
        v_transaction_id,v_user_id,COALESCE(v_profile.email,''),
        'withdraw',p_amount,v_account.balance,'USDT',p_network,
        'pending','Withdrawal request',pg_catalog.btrim(p_destination_address),p_request_id
    );

    INSERT INTO public.financial_events(
        request_id,user_id,transaction_id,event_type,payload,status,
        attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,v_user_id,v_transaction_id,'withdrawal_request',
        jsonb_build_object(
            'amount',p_amount,'network',p_network,
            'destination_address',pg_catalog.btrim(p_destination_address)
        ),
        'pending',0,10,v_user_id
    );

    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN pg_catalog.jsonb_build_object(
        'transaction_id',v_transaction_id,
        'request_id',p_request_id,
        'status',CASE WHEN v_apply_result->>'outcome'='rejected' THEN 'rejected' ELSE 'pending' END,
        'engine_processing_required',false,
        'outcome',v_apply_result->>'outcome',
        'reason',v_apply_result->>'reason',
        'account_version',v_apply_result->'account_version',
        'account_snapshot',v_apply_result->'account_snapshot',
        'idempotent',false
    );
END;
$$;


--
-- Name: admin_enqueue_balance_adjustment_v1(uuid, numeric, text, uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid) RETURNS jsonb
    LANGUAGE sql
    SET search_path TO ''
    AS $_$
    SELECT private.admin_enqueue_balance_adjustment_v1($1,$2,$3,$4);
$_$;


--
-- Name: admin_retry_failed_financial_event_v1(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.admin_retry_failed_financial_event_v1(p_request_id uuid) RETURNS jsonb
    LANGUAGE sql
    SET search_path TO ''
    AS $_$
    SELECT private.admin_retry_failed_financial_event_v1($1);
$_$;


--
-- Name: admin_review_transaction_v1(uuid, text, uuid, text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text DEFAULT NULL::text) RETURNS jsonb
    LANGUAGE sql
    SET search_path TO ''
    AS $_$
    SELECT private.admin_review_transaction_v1($1,$2,$3,$4);
$_$;


--
-- Name: engine_apply_financial_event_v1(uuid, text, bigint, text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.engine_apply_financial_event_v1(p_request_id uuid, p_worker_id text, p_expected_account_version bigint, p_reject_reason text DEFAULT NULL::text) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_event public.financial_events%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_tx public.transactions%ROWTYPE;
    v_amount numeric(24,8) := 0;
    v_delta numeric(24,8) := 0;
    v_balance numeric(24,8);
    v_equity numeric(24,8);
    v_free_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_account_version bigint;
    v_balance_changed boolean := false;
    v_outcome text := 'applied';
    v_reason text;
    v_snapshot jsonb;
    v_result jsonb;
BEGIN
    IF p_request_id IS NULL
       OR p_worker_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(p_worker_id)) < 1
       OR pg_catalog.length(p_worker_id) > 128
       OR p_expected_account_version IS NULL
       OR p_expected_account_version < 1 THEN
        RAISE EXCEPTION 'Financial apply parameters are invalid';
    END IF;

    SELECT * INTO v_event
    FROM public.financial_events
    WHERE request_id = p_request_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event does not exist';
    END IF;

    -- A response may be lost after commit. Replay the durable result exactly.
    IF v_event.status = 'completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent', true);
    END IF;

    -- Global lock order: Account -> Transaction -> Financial Event.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE user_id = v_event.user_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial trading account does not exist';
    END IF;

    IF v_account.account_version <> p_expected_account_version THEN
        RAISE EXCEPTION 'Financial account version conflict';
    END IF;

    IF v_event.transaction_id IS NOT NULL THEN
        SELECT * INTO v_tx
        FROM public.transactions
        WHERE id = v_event.transaction_id
          AND user_id = v_event.user_id
        FOR UPDATE;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Financial transaction does not exist';
        END IF;
    END IF;

    SELECT * INTO v_event
    FROM public.financial_events
    WHERE id = v_event.id
    FOR UPDATE;

    IF v_event.status <> 'processing'
       OR v_event.worker_id IS DISTINCT FROM p_worker_id
       OR v_event.lease_expires_at IS NULL
       OR v_event.lease_expires_at <= pg_catalog.now() THEN
        RAISE EXCEPTION 'Financial event lease is invalid or expired';
    END IF;

    v_amount := COALESCE((v_event.payload ->> 'amount')::numeric, 0);
    v_delta := COALESCE((v_event.payload ->> 'delta')::numeric, 0);

    IF v_amount::text IN ('NaN', 'Infinity', '-Infinity')
       OR v_delta::text IN ('NaN', 'Infinity', '-Infinity') THEN
        RAISE EXCEPTION 'Financial event amount is invalid';
    END IF;

    IF v_event.event_type IN (
        'deposit_approval', 'deposit_rejection',
        'withdrawal_approval', 'withdrawal_rejection', 'balance_adjustment'
    ) AND NOT EXISTS (
        SELECT 1 FROM public.profiles
        WHERE id = v_event.requested_by
          AND is_active = true
          AND role = 'admin'
    ) THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

    IF v_event.event_type = 'withdrawal_request'
       AND v_event.requested_by IS DISTINCT FROM v_event.user_id THEN
        RAISE EXCEPTION 'Withdrawal requester identity is invalid';
    END IF;

    v_balance := v_account.balance;

    CASE v_event.event_type
      WHEN 'deposit_approval' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'deposit'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'transaction_type' IS DISTINCT FROM 'deposit'
           OR v_event.payload ->> 'decision' IS DISTINCT FROM 'approve'
           OR v_amount <= 0 OR p_reject_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Deposit approval state is invalid';
        END IF;
        v_balance := v_account.balance + v_tx.amount;
        v_balance_changed := true;

      WHEN 'deposit_rejection' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'deposit'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'transaction_type' IS DISTINCT FROM 'deposit'
           OR v_event.payload ->> 'decision' IS DISTINCT FROM 'reject'
           OR v_amount <= 0 OR p_reject_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Deposit rejection state is invalid';
        END IF;

      WHEN 'withdrawal_request' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'withdraw'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'network' IS DISTINCT FROM v_tx.network
           OR v_event.payload ->> 'destination_address' IS DISTINCT FROM v_tx.destination_address
           OR v_amount <= 0 THEN
            RAISE EXCEPTION 'Withdrawal request state is invalid';
        END IF;

        IF p_reject_reason IS NOT NULL
           AND p_reject_reason <> 'withdrawal_active_orders' THEN
            RAISE EXCEPTION 'Withdrawal rejection reason is invalid';
        END IF;

        IF p_reject_reason IS NOT NULL THEN
            v_outcome := 'rejected';
            v_reason := p_reject_reason;
        ELSIF v_amount > v_account.balance THEN
            v_outcome := 'rejected';
            v_reason := 'insufficient_balance';
        ELSE
            -- The authenticated request RPC already checked persisted orders
            -- under this account lock. The Engine additionally checks local-first
            -- order intents accepted before the request. Later orders are allowed.
            v_balance := v_account.balance - v_tx.amount;
            v_balance_changed := true;
        END IF;

      WHEN 'withdrawal_approval' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'withdraw'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NULL OR v_tx.refunded_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'transaction_type' IS DISTINCT FROM 'withdraw'
           OR v_event.payload ->> 'decision' IS DISTINCT FROM 'approve'
           OR v_amount <= 0 OR p_reject_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Withdrawal approval state is invalid';
        END IF;
        -- Approval is status-only: no second debit and no account-version bump.

      WHEN 'withdrawal_rejection' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'withdraw'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NULL OR v_tx.refunded_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'transaction_type' IS DISTINCT FROM 'withdraw'
           OR v_event.payload ->> 'decision' IS DISTINCT FROM 'reject'
           OR v_amount <= 0 OR p_reject_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Withdrawal rejection state is invalid';
        END IF;
        v_balance := v_account.balance + v_amount;
        v_balance_changed := true;

      WHEN 'balance_adjustment' THEN
        IF v_event.transaction_id IS NOT NULL OR v_delta = 0
           OR p_reject_reason IS NOT NULL
           OR v_event.requested_by IS NULL
           OR pg_catalog.length(pg_catalog.btrim(COALESCE(v_event.payload ->> 'reason', ''))) < 3 THEN
            RAISE EXCEPTION 'Balance adjustment event is invalid';
        END IF;

        IF NOT EXISTS (
            SELECT 1 FROM public.profiles
            WHERE id = v_event.requested_by
              AND is_active = true
              AND role = 'admin'
        ) THEN
            RAISE EXCEPTION 'Active admin role is required';
        END IF;

        v_balance := v_account.balance + v_delta;
        v_balance_changed := true;

      ELSE
        RAISE EXCEPTION 'Unsupported financial event type';
    END CASE;

    IF v_balance < 0 THEN
        RAISE EXCEPTION 'Negative balance is permitted only through account liquidation';
    END IF;

    IF v_balance_changed THEN
        v_equity := v_balance + v_account.floating_pnl;
        v_free_margin := v_equity - v_account.used_margin - v_account.pending_margin;

        IF v_account.used_margin = 0 THEN
            v_margin_level := NULL;
        ELSE
            v_margin_level := pg_catalog.round(
                v_equity / v_account.used_margin * 100, 8
            );
        END IF;

        UPDATE public.trading_accounts
        SET balance = v_balance,
            equity = v_equity,
            floating_pnl = v_account.floating_pnl,
            used_margin = v_account.used_margin,
            free_margin = v_free_margin,
            pending_margin = v_account.pending_margin,
            margin_level = v_margin_level,
            account_version = account_version + 1,
            updated_at = pg_catalog.now()
        WHERE id = v_account.id
        RETURNING account_version INTO v_account_version;

        INSERT INTO public.balance_history(
            user_id, account_id, old_balance, new_balance,
            changed_by, reason, order_id, request_id
        ) VALUES (
            v_account.user_id, v_account.id, v_account.balance, v_balance,
            v_event.requested_by,
            'supabase_financial_' || v_event.event_type,
            NULL, p_request_id
        );
    ELSE
        v_equity := v_account.equity;
        v_free_margin := v_account.free_margin;
        v_margin_level := v_account.margin_level;
        v_account_version := v_account.account_version;
    END IF;

    IF v_event.transaction_id IS NOT NULL THEN
        CASE v_event.event_type
          WHEN 'deposit_approval' THEN
            UPDATE public.transactions
            SET status = 'completed',
                reviewed_by = v_event.requested_by,
                reviewed_at = pg_catalog.now(),
                applied_at = pg_catalog.now(),
                admin_note = v_event.payload ->> 'admin_note',
                updated_at = pg_catalog.now()
            WHERE id = v_tx.id;

          WHEN 'deposit_rejection' THEN
            UPDATE public.transactions
            SET status = 'rejected',
                reviewed_by = v_event.requested_by,
                reviewed_at = pg_catalog.now(),
                admin_note = v_event.payload ->> 'admin_note',
                updated_at = pg_catalog.now()
            WHERE id = v_tx.id;

          WHEN 'withdrawal_request' THEN
            IF v_outcome = 'applied' THEN
                UPDATE public.transactions
                SET applied_at = pg_catalog.now(),
                    updated_at = pg_catalog.now()
                WHERE id = v_tx.id;
            ELSE
                UPDATE public.transactions
                SET status = 'rejected',
                    admin_note = CASE
                        WHEN v_reason = 'withdrawal_active_orders'
                        THEN 'Close all open positions and pending orders before submitting a withdrawal request.'
                        ELSE 'Withdrawal amount exceeds current account balance.'
                    END,
                    updated_at = pg_catalog.now()
                WHERE id = v_tx.id;
            END IF;

          WHEN 'withdrawal_approval' THEN
            UPDATE public.transactions
            SET status = 'completed',
                reviewed_by = v_event.requested_by,
                reviewed_at = pg_catalog.now(),
                admin_note = v_event.payload ->> 'admin_note',
                updated_at = pg_catalog.now()
            WHERE id = v_tx.id;

          WHEN 'withdrawal_rejection' THEN
            UPDATE public.transactions
            SET status = 'rejected',
                reviewed_by = v_event.requested_by,
                reviewed_at = pg_catalog.now(),
                refunded_at = pg_catalog.now(),
                admin_note = v_event.payload ->> 'admin_note',
                updated_at = pg_catalog.now()
            WHERE id = v_tx.id;
        END CASE;
    END IF;

    v_snapshot := pg_catalog.jsonb_build_object(
        'balance', v_balance,
        'equity', v_equity,
        'floating_pnl', v_account.floating_pnl,
        'used_margin', v_account.used_margin,
        'free_margin', v_free_margin,
        'pending_margin', v_account.pending_margin,
        'margin_level', v_margin_level,
        'withdrawal_review_pending', false
    );

    v_result := pg_catalog.jsonb_build_object(
        'request_id', p_request_id,
        'event_type', v_event.event_type,
        'transaction_id', v_event.transaction_id,
        'account_version', v_account_version,
        'account_snapshot', v_snapshot,
        'outcome', v_outcome,
        'reason', v_reason,
        'idempotent', false
    );

    UPDATE public.financial_events
    SET status = 'completed',
        result = v_result,
        worker_id = NULL,
        locked_at = NULL,
        lease_expires_at = NULL,
        last_error = NULL,
        completed_at = pg_catalog.now(),
        updated_at = pg_catalog.now()
    WHERE id = v_event.id;

    RETURN v_result;
END;
$$;


--
-- Name: FUNCTION engine_apply_financial_event_v1(p_request_id uuid, p_worker_id text, p_expected_account_version bigint, p_reject_reason text); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.engine_apply_financial_event_v1(p_request_id uuid, p_worker_id text, p_expected_account_version bigint, p_reject_reason text) IS 'Atomically applies financial balance mutations in Supabase; the Engine supplies only event identity, lease owner, account version, and a local-first withdrawal rejection reason.';


--
-- Name: engine_bootstrap_account_v1(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.engine_bootstrap_account_v1(p_user_id uuid) RETURNS jsonb
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO ''
    AS $$
WITH profile_row AS (
    SELECT p.id, p.email, p.role, p.is_active
    FROM public.profiles AS p
    WHERE p.id = p_user_id
),
account_row AS (
    SELECT
        a.id, a.user_id, a.balance, a.equity, a.floating_pnl,
        a.used_margin, a.free_margin, a.pending_margin, a.margin_level,
        a.leverage, a.account_version, a.liquidation_status,
        a.liquidated_at, a.liquidation_id, a.is_active, a.updated_at
    FROM public.trading_accounts AS a
    WHERE a.user_id = p_user_id
),
active_orders AS (
    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'id', o.id,
                'account_id', o.account_id,
                'user_id', o.user_id,
                'symbol', o.symbol,
                'side', o.side,
                'order_type', o.order_type,
                'size', o.size,
                'status', o.status,
                'pending_price', o.pending_price,
                'entry_price', o.entry_price,
                'exit_price', o.exit_price,
                'take_profit', o.take_profit,
                'stop_loss', o.stop_loss,
                'leverage', o.leverage,
                'margin', o.margin,
                'commission', o.commission,
                'pnl', o.pnl,
                'close_reason', o.close_reason,
                'cancel_reason', o.cancel_reason,
                'reject_reason', o.reject_reason,
                'client_request_id', o.client_request_id,
                'version', o.version,
                'liquidation_id', o.liquidation_id,
                'created_at', o.created_at,
                'updated_at', o.updated_at,
                'filled_at', o.filled_at,
                'closed_at', o.closed_at,
                'execution_request_id', o.execution_request_id
            )
            ORDER BY o.created_at, o.id
        ),
        '[]'::jsonb
    ) AS items
    FROM public.orders AS o
    JOIN account_row AS a ON a.id = o.account_id
    WHERE o.user_id = p_user_id
      AND o.status IN ('open', 'pending')
),
unresolved_financial_events AS (
    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'id', e.id,
                'request_id', e.request_id,
                'user_id', e.user_id,
                'transaction_id', e.transaction_id,
                'event_type', e.event_type,
                'payload', e.payload,
                'status', e.status,
                'created_at', e.created_at
            )
            ORDER BY e.created_at, e.id
        ),
        '[]'::jsonb
    ) AS items
    FROM public.financial_events AS e
    WHERE e.user_id = p_user_id
      AND e.status IN ('pending', 'processing', 'failed')
)
SELECT jsonb_build_object(
    'schema_contract', 'engine_first_v1',
    'user_id', p_user_id,
    'profile', (SELECT to_jsonb(p) FROM profile_row AS p),
    'account', (SELECT to_jsonb(a) FROM account_row AS a),
    'active_orders', (SELECT items FROM active_orders),
    'unresolved_financial_events', (SELECT items FROM unresolved_financial_events),
    'account_exists', EXISTS (SELECT 1 FROM account_row),
    'profile_exists', EXISTS (SELECT 1 FROM profile_row),
    'has_active_orders', jsonb_array_length((SELECT items FROM active_orders)) > 0,
    'can_trade',
        COALESCE((SELECT p.is_active FROM profile_row AS p), false)
        AND COALESCE((SELECT a.is_active FROM account_row AS a), false)
        AND COALESCE((SELECT a.liquidation_status = 'active' FROM account_row AS a), false)
        AND COALESCE((SELECT p.role <> 'deputy' FROM profile_row AS p), false)
);
$$;


--
-- Name: FUNCTION engine_bootstrap_account_v1(p_user_id uuid); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.engine_bootstrap_account_v1(p_user_id uuid) IS 'Engine-only cold-start bootstrap. Returns profile, account snapshot, all open/pending orders, and unresolved financial events in one statement snapshot. Never used as per-order polling when the local Engine runtime already has active orders.';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: financial_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.financial_events (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    request_id uuid NOT NULL,
    user_id uuid NOT NULL,
    transaction_id uuid,
    event_type text NOT NULL,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    max_attempts integer DEFAULT 10 NOT NULL,
    worker_id text,
    locked_at timestamp with time zone,
    lease_expires_at timestamp with time zone,
    last_attempt_at timestamp with time zone,
    next_attempt_at timestamp with time zone DEFAULT now() NOT NULL,
    last_error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    requested_by uuid,
    result jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT financial_events_attempts_check CHECK ((attempts >= 0)),
    CONSTRAINT financial_events_check CHECK (((status <> 'processing'::text) OR ((worker_id IS NOT NULL) AND (locked_at IS NOT NULL) AND (lease_expires_at IS NOT NULL)))),
    CONSTRAINT financial_events_check1 CHECK ((((status = 'completed'::text) AND (completed_at IS NOT NULL)) OR ((status <> 'completed'::text) AND (completed_at IS NULL)))),
    CONSTRAINT financial_events_event_type_check CHECK ((event_type = ANY (ARRAY['deposit_approval'::text, 'deposit_rejection'::text, 'withdrawal_request'::text, 'withdrawal_approval'::text, 'withdrawal_rejection'::text, 'balance_adjustment'::text]))),
    CONSTRAINT financial_events_max_attempts_check CHECK ((max_attempts > 0)),
    CONSTRAINT financial_events_payload_check CHECK ((jsonb_typeof(payload) = 'object'::text)),
    CONSTRAINT financial_events_result_check CHECK ((jsonb_typeof(result) = 'object'::text)),
    CONSTRAINT financial_events_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'processing'::text, 'completed'::text, 'failed'::text])))
);


--
-- Name: engine_claim_financial_events_v1(text, integer, integer); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.engine_claim_financial_events_v1(p_worker_id text, p_batch_size integer DEFAULT 10, p_lease_seconds integer DEFAULT 60) RETURNS SETOF public.financial_events
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
BEGIN
    IF p_worker_id IS NULL OR pg_catalog.length(pg_catalog.btrim(p_worker_id)) < 1
       OR pg_catalog.length(p_worker_id) > 128
       OR p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 50
       OR p_lease_seconds IS NULL OR p_lease_seconds < 10 OR p_lease_seconds > 300 THEN
        RAISE EXCEPTION 'Financial event claim parameters are invalid';
    END IF;

    -- Exhausted pending events fail immediately. Exhausted processing events
    -- fail only after their lease expires, so a live worker is never pre-empted.
    UPDATE public.financial_events AS e
    SET status = 'failed',
        worker_id = NULL,
        locked_at = NULL,
        lease_expires_at = NULL,
        last_error = COALESCE(
            e.last_error,
            'Maximum delivery attempts exhausted; processing lease expired or event was never claimable'
        ),
        updated_at = pg_catalog.now()
    WHERE e.attempts >= e.max_attempts
      AND (
          e.status = 'pending'
          OR (
              e.status = 'processing'
              AND e.lease_expires_at <= pg_catalog.now()
          )
      );

    RETURN QUERY
    WITH candidates AS (
        SELECT e.id
        FROM public.financial_events AS e
        WHERE e.attempts < e.max_attempts
          AND e.next_attempt_at <= pg_catalog.now()
          AND (
              e.status = 'pending'
              OR (e.status = 'processing' AND e.lease_expires_at <= pg_catalog.now())
          )
          AND NOT EXISTS (
              SELECT 1
              FROM public.financial_events AS earlier
              WHERE earlier.user_id = e.user_id
                AND (earlier.created_at, earlier.id) < (e.created_at, e.id)
                AND earlier.status <> 'completed'
          )
        ORDER BY e.created_at, e.id
        LIMIT p_batch_size
        FOR UPDATE SKIP LOCKED
    )
    UPDATE public.financial_events AS e
    SET status = 'processing',
        attempts = e.attempts + 1,
        worker_id = p_worker_id,
        locked_at = pg_catalog.now(),
        lease_expires_at = pg_catalog.now() + pg_catalog.make_interval(secs => p_lease_seconds),
        last_attempt_at = pg_catalog.now(),
        updated_at = pg_catalog.now()
    FROM candidates AS c
    WHERE e.id = c.id
    RETURNING e.*;
END;
$$;


--
-- Name: FUNCTION engine_claim_financial_events_v1(p_worker_id text, p_batch_size integer, p_lease_seconds integer); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.engine_claim_financial_events_v1(p_worker_id text, p_batch_size integer, p_lease_seconds integer) IS 'Claims durable financial events in FIFO order per user. An earlier unresolved event blocks later events for that user.';


--
-- Name: engine_complete_financial_event_v1(uuid, text, text, text, bigint, jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.engine_complete_financial_event_v1(p_request_id uuid, p_worker_id text, p_outcome text, p_reason text, p_expected_account_version bigint, p_account_snapshot jsonb) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_event public.financial_events%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_tx public.transactions%ROWTYPE;
    v_amount numeric(24,8);
    v_delta numeric(24,8);
    v_expected_balance numeric(24,8);
    v_balance numeric(24,8);
    v_equity numeric(24,8);
    v_floating_pnl numeric(24,8);
    v_used_margin numeric(24,8);
    v_free_margin numeric(24,8);
    v_pending_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_expected_equity numeric(24,8);
    v_expected_free_margin numeric(24,8);
    v_expected_margin_level numeric(24,8);
    v_result jsonb;
BEGIN
    IF p_request_id IS NULL OR p_worker_id IS NULL
       OR p_outcome IS NULL OR p_outcome NOT IN ('applied','rejected')
       OR p_expected_account_version IS NULL OR p_expected_account_version < 1
       OR p_account_snapshot IS NULL
       OR pg_catalog.jsonb_typeof(p_account_snapshot) <> 'object'
       OR NOT (p_account_snapshot ?& ARRAY[
           'balance','equity','floating_pnl','used_margin',
           'free_margin','pending_margin','margin_level'
       ]) THEN
        RAISE EXCEPTION 'Financial completion payload is invalid';
    END IF;

    IF p_outcome='rejected' AND pg_catalog.length(pg_catalog.btrim(COALESCE(p_reason,''))) < 3 THEN
        RAISE EXCEPTION 'A rejected financial event requires a reason';
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE request_id=p_request_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event does not exist';
    END IF;

    IF v_event.status='completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent',true);
    END IF;

    -- Global lock order: Account -> Transaction -> Financial Event.
    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_event.user_id FOR UPDATE;

    IF NOT FOUND OR v_account.account_version <> p_expected_account_version THEN
        RAISE EXCEPTION 'Financial account version conflict or missing account';
    END IF;

    IF v_event.transaction_id IS NOT NULL THEN
        SELECT * INTO v_tx FROM public.transactions
        WHERE id=v_event.transaction_id AND user_id=v_event.user_id
        FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Financial transaction does not exist';
        END IF;
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE id=v_event.id FOR UPDATE;

    IF v_event.status <> 'processing'
       OR v_event.worker_id IS DISTINCT FROM p_worker_id
       OR v_event.lease_expires_at IS NULL
       OR v_event.lease_expires_at <= pg_catalog.now() THEN
        RAISE EXCEPTION 'Financial event lease is invalid or expired';
    END IF;

    v_amount := COALESCE((v_event.payload->>'amount')::numeric,0);
    v_delta := COALESCE((v_event.payload->>'delta')::numeric,0);
    v_expected_balance := v_account.balance;

    CASE v_event.event_type
      WHEN 'deposit_approval' THEN
        IF v_tx.type <> 'deposit' OR v_tx.status <> 'pending' OR p_outcome <> 'applied'
           OR v_amount <= 0 THEN
            RAISE EXCEPTION 'Deposit approval state is invalid';
        END IF;
        v_expected_balance := v_account.balance+v_amount;

      WHEN 'deposit_rejection' THEN
        IF v_tx.type <> 'deposit' OR v_tx.status <> 'pending' OR p_outcome <> 'applied' THEN
            RAISE EXCEPTION 'Deposit rejection state is invalid';
        END IF;

      WHEN 'withdrawal_request' THEN
        IF v_tx.type <> 'withdraw' OR v_tx.status <> 'pending' OR v_amount <= 0 THEN
            RAISE EXCEPTION 'Withdrawal request state is invalid';
        END IF;
        IF p_outcome='applied' THEN
            -- Flatness is enforced atomically by request_withdrawal_v1 at the
            -- instant the user registers the request. New orders after that
            -- point are allowed and must not invalidate this debit.
            IF v_amount > v_account.balance THEN
                RAISE EXCEPTION 'Withdrawal amount is not available';
            END IF;
            v_expected_balance := v_account.balance-v_amount;
        END IF;

      WHEN 'withdrawal_approval' THEN
        IF v_tx.type <> 'withdraw' OR v_tx.status <> 'pending'
           OR v_tx.applied_at IS NULL OR p_outcome <> 'applied' THEN
            RAISE EXCEPTION 'Withdrawal approval state is invalid';
        END IF;

      WHEN 'withdrawal_rejection' THEN
        IF v_tx.type <> 'withdraw' OR v_tx.status <> 'pending'
           OR v_tx.applied_at IS NULL OR p_outcome <> 'applied' THEN
            RAISE EXCEPTION 'Withdrawal rejection state is invalid';
        END IF;
        v_expected_balance := v_account.balance+v_amount;

      WHEN 'balance_adjustment' THEN
        IF v_event.transaction_id IS NOT NULL OR p_outcome <> 'applied'
           OR v_delta=0 THEN
            RAISE EXCEPTION 'Balance adjustment event is invalid';
        END IF;
        v_expected_balance := v_account.balance+v_delta;

      ELSE
        RAISE EXCEPTION 'Unsupported financial event type';
    END CASE;

    IF v_expected_balance < 0 THEN
        RAISE EXCEPTION 'Negative balance is permitted only through account liquidation';
    END IF;

    IF pg_catalog.jsonb_typeof(p_account_snapshot->'balance') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'equity') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'floating_pnl') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'used_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'free_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'pending_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'margin_level') NOT IN ('number','null') THEN
        RAISE EXCEPTION 'Financial account snapshot contains invalid values';
    END IF;

    v_balance := (p_account_snapshot->>'balance')::numeric;
    v_equity := (p_account_snapshot->>'equity')::numeric;
    v_floating_pnl := (p_account_snapshot->>'floating_pnl')::numeric;
    v_used_margin := (p_account_snapshot->>'used_margin')::numeric;
    v_free_margin := (p_account_snapshot->>'free_margin')::numeric;
    v_pending_margin := (p_account_snapshot->>'pending_margin')::numeric;

    IF p_account_snapshot->'margin_level'='null'::jsonb THEN
        v_margin_level := NULL;
    ELSE
        v_margin_level := (p_account_snapshot->>'margin_level')::numeric;
    END IF;

    IF v_balance IS DISTINCT FROM v_expected_balance
       OR v_used_margin < 0 OR v_pending_margin < 0 THEN
        RAISE EXCEPTION 'Financial account balance or margin delta is invalid';
    END IF;

    IF v_event.event_type IN (
        'withdrawal_request','withdrawal_approval','withdrawal_rejection'
    ) THEN
        -- All three withdrawal events preserve positions and margin. The
        -- request-time flatness check belongs to the authenticated request RPC;
        -- approval/rejection never close or rewrite orders.
        IF v_used_margin IS DISTINCT FROM v_account.used_margin
           OR v_pending_margin IS DISTINCT FROM v_account.pending_margin THEN
            RAISE EXCEPTION 'Withdrawal processing cannot alter trading margins';
        END IF;
    ELSE
        IF v_used_margin IS DISTINCT FROM v_account.used_margin
           OR v_pending_margin IS DISTINCT FROM v_account.pending_margin THEN
            RAISE EXCEPTION 'Non-withdrawal financial event cannot alter trading margins';
        END IF;
    END IF;

    v_expected_equity := v_balance+v_floating_pnl;
    v_expected_free_margin := v_expected_equity-v_used_margin-v_pending_margin;

    IF v_equity IS DISTINCT FROM v_expected_equity
       OR v_free_margin IS DISTINCT FROM v_expected_free_margin THEN
        RAISE EXCEPTION 'Financial equity or free-margin calculation is invalid';
    END IF;

    IF v_used_margin=0 THEN
        IF v_margin_level IS NOT NULL THEN
            RAISE EXCEPTION 'Margin level must be NULL when used margin is zero';
        END IF;
    ELSE
        v_expected_margin_level := pg_catalog.round(v_equity/v_used_margin*100,8);
        IF v_margin_level IS DISTINCT FROM v_expected_margin_level THEN
            RAISE EXCEPTION 'Financial margin-level calculation is invalid';
        END IF;
    END IF;

    IF v_event.event_type <> 'withdrawal_approval' THEN
        UPDATE public.trading_accounts SET
            balance=v_balance,equity=v_equity,floating_pnl=v_floating_pnl,
            used_margin=v_used_margin,free_margin=v_free_margin,
            pending_margin=v_pending_margin,margin_level=v_margin_level,
            account_version=account_version+1
        WHERE id=v_account.id;
    END IF;

    IF v_account.balance IS DISTINCT FROM v_balance THEN
        INSERT INTO public.balance_history(
            user_id,account_id,old_balance,new_balance,changed_by,reason,order_id,request_id
        ) VALUES (
            v_account.user_id,v_account.id,v_account.balance,v_balance,
            v_event.requested_by,'engine_financial_'||v_event.event_type,NULL,p_request_id
        );
    END IF;

    IF v_event.transaction_id IS NOT NULL THEN
        IF v_event.event_type='deposit_approval' THEN
            UPDATE public.transactions SET
                status='completed',reviewed_by=v_event.requested_by,
                reviewed_at=pg_catalog.now(),applied_at=pg_catalog.now(),
                admin_note=v_event.payload->>'admin_note'
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='deposit_rejection' THEN
            UPDATE public.transactions SET
                status='rejected',reviewed_by=v_event.requested_by,
                reviewed_at=pg_catalog.now(),admin_note=v_event.payload->>'admin_note'
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='withdrawal_request' AND p_outcome='applied' THEN
            UPDATE public.transactions SET applied_at=pg_catalog.now()
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='withdrawal_request' AND p_outcome='rejected' THEN
            UPDATE public.transactions SET
                status='rejected',
                admin_note=CASE
                    WHEN p_reason='withdrawal_active_orders'
                    THEN 'Close all open positions and pending orders before submitting a withdrawal request.'
                    ELSE COALESCE(p_reason,'engine_rejected_withdrawal')
                END
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='withdrawal_approval' THEN
            UPDATE public.transactions SET
                status='completed',reviewed_by=v_event.requested_by,
                reviewed_at=pg_catalog.now(),
                admin_note=v_event.payload->>'admin_note'
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='withdrawal_rejection' THEN
            UPDATE public.transactions SET
                status='rejected',reviewed_by=v_event.requested_by,
                reviewed_at=pg_catalog.now(),refunded_at=pg_catalog.now(),
                admin_note=v_event.payload->>'admin_note'
            WHERE id=v_tx.id;
        END IF;
    END IF;

    v_result := jsonb_build_object(
        'request_id',p_request_id,
        'event_type',v_event.event_type,
        'transaction_id',v_event.transaction_id,
        'account_version',CASE
            WHEN v_event.event_type='withdrawal_approval'
            THEN v_account.account_version
            ELSE v_account.account_version+1
        END,
        'account_snapshot',p_account_snapshot,
        'outcome',p_outcome,
        'idempotent',false
    );

    UPDATE public.financial_events SET
        status='completed',result=v_result,
        worker_id=NULL,locked_at=NULL,lease_expires_at=NULL,
        last_error=NULL,completed_at=pg_catalog.now(),updated_at=pg_catalog.now()
    WHERE id=v_event.id;

    RETURN v_result;
END;
$$;


--
-- Name: FUNCTION engine_complete_financial_event_v1(p_request_id uuid, p_worker_id text, p_outcome text, p_reason text, p_expected_account_version bigint, p_account_snapshot jsonb); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.engine_complete_financial_event_v1(p_request_id uuid, p_worker_id text, p_outcome text, p_reason text, p_expected_account_version bigint, p_account_snapshot jsonb) IS 'Engine-only atomic financial-event completion. Applies validated account snapshot and transaction lifecycle in one database transaction.';


--
-- Name: engine_fail_financial_event_v1(uuid, text, text, integer); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.engine_fail_financial_event_v1(p_request_id uuid, p_worker_id text, p_error text, p_retry_delay_seconds integer DEFAULT 5) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_event public.financial_events%ROWTYPE;
    v_new_status text;
BEGIN
    IF p_request_id IS NULL OR p_worker_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(p_worker_id)) < 1
       OR p_retry_delay_seconds < 1 OR p_retry_delay_seconds > 3600 THEN
        RAISE EXCEPTION 'Financial event failure parameters are invalid';
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE request_id=p_request_id FOR UPDATE;

    IF NOT FOUND OR v_event.status <> 'processing'
       OR v_event.worker_id IS DISTINCT FROM p_worker_id THEN
        RAISE EXCEPTION 'Financial event lease is not owned by this worker';
    END IF;

    v_new_status := CASE WHEN v_event.attempts >= v_event.max_attempts
        THEN 'failed' ELSE 'pending' END;

    UPDATE public.financial_events SET
        status=v_new_status,
        worker_id=NULL,locked_at=NULL,lease_expires_at=NULL,
        last_error=pg_catalog.left(COALESCE(p_error,'unknown engine error'),2000),
        next_attempt_at=pg_catalog.now()
            + pg_catalog.make_interval(secs=>LEAST(p_retry_delay_seconds,300)),
        updated_at=pg_catalog.now()
    WHERE id=v_event.id;

    RETURN jsonb_build_object(
        'request_id',p_request_id,'status',v_new_status,
        'attempts',v_event.attempts
    );
END;
$$;


--
-- Name: engine_register_order_intent_v1(jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.engine_register_order_intent_v1(p_intent jsonb) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_request_id uuid;
    v_user_id uuid;
    v_account_id uuid;
    v_role text;
    v_size numeric;
    v_event public.order_events%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
BEGIN
    IF p_intent IS NULL OR pg_catalog.jsonb_typeof(p_intent) <> 'object'
       OR NOT (p_intent ?& ARRAY[
           'request_id','user_id','account_id','operation',
           'symbol','side','order_type','size'
       ])
       OR p_intent->>'operation' <> 'place_order'
       OR pg_catalog.jsonb_typeof(p_intent->'request_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'user_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'account_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'symbol') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'side') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'order_type') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'size') <> 'string' THEN
        RAISE EXCEPTION 'Order intent payload is invalid';
    END IF;

    v_request_id := (p_intent->>'request_id')::uuid;
    v_user_id := (p_intent->>'user_id')::uuid;
    v_account_id := (p_intent->>'account_id')::uuid;
    v_size := (p_intent->>'size')::numeric;

    IF v_request_id IS NULL OR v_user_id IS NULL OR v_account_id IS NULL
       OR pg_catalog.btrim(p_intent->>'symbol') = ''
       OR p_intent->>'side' NOT IN ('buy','sell')
       OR p_intent->>'order_type' NOT IN ('market','limit','stop')
       OR v_size::text IN ('NaN','Infinity','-Infinity') OR v_size <= 0 THEN
        RAISE EXCEPTION 'Order intent identity or terms are invalid';
    END IF;

    SELECT role INTO v_role
    FROM public.profiles
    WHERE id=v_user_id AND is_active=true;
    IF v_role IS NULL OR v_role NOT IN ('user','admin') THEN
        RAISE EXCEPTION 'Account is not eligible for trading';
    END IF;

    -- Serialize order-intent registration with withdrawal and financial writes.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE id=v_account_id AND user_id=v_user_id
    FOR UPDATE;
    IF NOT FOUND OR NOT v_account.is_active
       OR v_account.liquidation_status <> 'active' THEN
        RAISE EXCEPTION 'Trading account is unavailable for order intent';
    END IF;

    SELECT * INTO v_event
    FROM public.order_events
    WHERE request_id=v_request_id
    FOR UPDATE;

    IF FOUND THEN
        IF v_event.user_id <> v_user_id OR v_event.event_type <> 'place_order' THEN
            RAISE EXCEPTION 'Order intent request ID is already used';
        END IF;

        IF v_event.status='pending' AND v_event.payload=p_intent THEN
            RETURN pg_catalog.jsonb_build_object(
                'request_id',v_request_id,'status','pending','idempotent',true
            );
        END IF;

        IF v_event.status='rejected' AND v_event.payload=p_intent THEN
            UPDATE public.order_events
            SET status='pending',attempts=0,last_error=NULL,result='{}'::jsonb,
                updated_at=pg_catalog.now(),completed_at=NULL
            WHERE id=v_event.id;
            RETURN pg_catalog.jsonb_build_object(
                'request_id',v_request_id,'status','pending','idempotent',true
            );
        END IF;

        IF v_event.status='completed'
           AND v_event.payload->>'request_id'=v_request_id::text
           AND v_event.payload->>'user_id'=v_user_id::text
           AND v_event.payload->>'account_id'=v_account_id::text
           AND v_event.payload->>'event_type'='place_order'
           AND v_event.payload->'order'->>'client_request_id'=v_request_id::text
           AND v_event.payload->'order'->>'symbol'=p_intent->>'symbol'
           AND v_event.payload->'order'->>'side'=p_intent->>'side'
           AND v_event.payload->'order'->>'order_type'=p_intent->>'order_type'
           AND (v_event.payload->'order'->>'size')::numeric=v_size
           AND (v_event.payload->'order'->>'pending_price')::numeric
               IS NOT DISTINCT FROM (p_intent->>'pending_price')::numeric
           AND (v_event.payload->'order'->>'stop_loss')::numeric
               IS NOT DISTINCT FROM (p_intent->>'stop_loss')::numeric
           AND (v_event.payload->'order'->>'take_profit')::numeric
               IS NOT DISTINCT FROM (p_intent->>'take_profit')::numeric THEN
            RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent',true);
        END IF;

        RAISE EXCEPTION 'Order intent request ID was reused with different data';
    END IF;

    INSERT INTO public.order_events(
        request_id,user_id,event_type,payload,status,attempts,max_attempts,
        result,created_at,updated_at
    ) VALUES (
        v_request_id,v_user_id,'place_order',p_intent,'pending',0,10,
        '{}'::jsonb,pg_catalog.now(),pg_catalog.now()
    );

    RETURN pg_catalog.jsonb_build_object(
        'request_id',v_request_id,'status','pending','idempotent',false
    );
END;
$$;


--
-- Name: engine_reject_order_intent_v1(uuid, uuid, text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.engine_reject_order_intent_v1(p_request_id uuid, p_user_id uuid, p_error text) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_event public.order_events%ROWTYPE;
    v_result jsonb;
BEGIN
    IF p_request_id IS NULL OR p_user_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(COALESCE(p_error,''))) < 1 THEN
        RAISE EXCEPTION 'Order intent rejection parameters are invalid';
    END IF;

    SELECT * INTO v_event
    FROM public.order_events
    WHERE request_id=p_request_id AND user_id=p_user_id
      AND event_type='place_order'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Order intent does not exist';
    END IF;

    IF v_event.status='completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent',true);
    END IF;

    IF v_event.status='rejected' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent',true);
    END IF;

    IF v_event.status <> 'pending' THEN
        RAISE EXCEPTION 'Order intent cannot be rejected from its current state';
    END IF;

    v_result := pg_catalog.jsonb_build_object(
        'request_id',p_request_id,'user_id',p_user_id,
        'status','rejected','reason',pg_catalog.left(p_error,1000),
        'idempotent',false
    );

    UPDATE public.order_events
    SET status='rejected',last_error=pg_catalog.left(p_error,1000),
        result=v_result,updated_at=pg_catalog.now(),completed_at=NULL
    WHERE id=v_event.id;

    RETURN v_result;
END;
$$;


--
-- Name: engine_renew_financial_event_v1(uuid, text, integer); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.engine_renew_financial_event_v1(p_request_id uuid, p_worker_id text, p_lease_seconds integer DEFAULT 60) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_event public.financial_events%ROWTYPE;
BEGIN
    IF p_request_id IS NULL OR p_worker_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(p_worker_id)) < 1
       OR pg_catalog.length(p_worker_id) > 128
       OR p_lease_seconds IS NULL OR p_lease_seconds < 10 OR p_lease_seconds > 300 THEN
        RAISE EXCEPTION 'Financial event renewal parameters are invalid';
    END IF;

    UPDATE public.financial_events SET
        lease_expires_at=pg_catalog.now()+pg_catalog.make_interval(secs=>p_lease_seconds),
        updated_at=pg_catalog.now()
    WHERE request_id=p_request_id
      AND status='processing'
      AND worker_id=p_worker_id
      AND lease_expires_at > pg_catalog.now()
    RETURNING * INTO v_event;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event lease cannot be renewed';
    END IF;

    RETURN jsonb_build_object(
        'request_id',p_request_id,
        'lease_expires_at',v_event.lease_expires_at,
        'worker_id',v_event.worker_id
    );
END;
$$;


--
-- Name: handle_new_user_v2(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.handle_new_user_v2() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
begin
  insert into public.profiles(id,full_name,email,role)
  values (
    new.id,
    coalesce(nullif(new.raw_user_meta_data->>'full_name',''),
             pg_catalog.split_part(coalesce(new.email,''),'@',1)),
    new.email,
    'user'
  );
  insert into public.trading_accounts(user_id) values (new.id);
  return new;
end;
$$;


--
-- Name: request_deposit_v1(uuid, numeric, uuid, text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text) RETURNS jsonb
    LANGUAGE sql
    SET search_path TO ''
    AS $_$
    SELECT private.request_deposit_v1($1,$2,$3,$4);
$_$;


--
-- Name: request_withdrawal_v1(uuid, numeric, text, text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text) RETURNS jsonb
    LANGUAGE sql
    SET search_path TO ''
    AS $_$
    SELECT private.request_withdrawal_v1($1,$2,$3,$4);
$_$;


--
-- Name: rls_auto_enable(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.rls_auto_enable() RETURNS event_trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
DECLARE
  cmd record;
  tbl name;
BEGIN
  FOR cmd IN
    SELECT *
    FROM pg_event_trigger_ddl_commands()
    WHERE command_tag IN ('CREATE TABLE', 'CREATE TABLE AS', 'SELECT INTO')
      AND object_type IN ('table','partitioned table')
  LOOP
     IF cmd.schema_name IS NOT NULL AND cmd.schema_name IN ('public') AND cmd.schema_name NOT IN ('pg_catalog','information_schema') AND cmd.schema_name NOT LIKE 'pg_toast%' AND cmd.schema_name NOT LIKE 'pg_temp%' THEN
      BEGIN
        SELECT c.relname INTO tbl FROM pg_catalog.pg_class c WHERE c.oid = cmd.objid;
        EXECUTE format('alter table if exists %I.%I enable row level security', cmd.schema_name, tbl);
        RAISE LOG 'rls_auto_enable: enabled RLS on %', cmd.object_identity;
      EXCEPTION
        WHEN OTHERS THEN
          RAISE LOG 'rls_auto_enable: failed to enable RLS on %', cmd.object_identity;
      END;
     ELSE
        RAISE LOG 'rls_auto_enable: skip % (either system schema or not in enforced list: %.)', cmd.object_identity, cmd.schema_name;
     END IF;
  END LOOP;
END;
$$;


--
-- Name: set_updated_at(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.set_updated_at() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO ''
    AS $$
begin
  new.updated_at = pg_catalog.now();
  return new;
end;
$$;


--
-- Name: sync_engine_liquidation_result_v1(jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sync_engine_liquidation_result_v1(p_sync_payload jsonb) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_request_id uuid;
    v_user_id uuid;
    v_account_id uuid;
    v_liquidation_id uuid;
    v_expected_account_version bigint;
    v_orders jsonb;
    v_snapshot jsonb;
    v_account public.trading_accounts%ROWTYPE;
    v_receipt public.liquidation_events%ROWTYPE;
    v_item jsonb;
    v_old_order public.orders%ROWTYPE;
    v_order public.orders%ROWTYPE;
    v_instrument public.instruments%ROWTYPE;
    v_expected_balance numeric(24,8);
    v_balance numeric(24,8);
    v_equity numeric(24,8);
    v_floating_pnl numeric(24,8);
    v_used_margin numeric(24,8);
    v_free_margin numeric(24,8);
    v_pending_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_open_margin numeric(24,8) := 0;
    v_pending_margin_total numeric(24,8) := 0;
    v_realized_pnl numeric(24,8) := 0;
    v_active_count integer;
    v_payload_count integer;
    v_result jsonb;
BEGIN
    IF p_sync_payload IS NULL OR pg_catalog.jsonb_typeof(p_sync_payload) <> 'object'
       OR NOT (p_sync_payload ?& ARRAY[
           'request_id','user_id','account_id','expected_account_version',
           'liquidation_id','orders','account_snapshot'
       ]) THEN
        RAISE EXCEPTION 'Liquidation sync payload is incomplete';
    END IF;

    IF pg_catalog.jsonb_typeof(p_sync_payload->'request_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'user_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'expected_account_version') <> 'number'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'liquidation_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'orders') <> 'array'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_snapshot') <> 'object' THEN
        RAISE EXCEPTION 'Liquidation sync payload has invalid field types';
    END IF;

    v_request_id := (p_sync_payload->>'request_id')::uuid;
    v_user_id := (p_sync_payload->>'user_id')::uuid;
    v_account_id := (p_sync_payload->>'account_id')::uuid;
    v_expected_account_version := (p_sync_payload->>'expected_account_version')::bigint;
    v_liquidation_id := (p_sync_payload->>'liquidation_id')::uuid;
    v_orders := p_sync_payload->'orders';
    v_snapshot := p_sync_payload->'account_snapshot';

    IF v_request_id IS NULL OR v_user_id IS NULL OR v_account_id IS NULL
       OR v_liquidation_id IS NULL OR v_expected_account_version < 1
       OR NOT (v_snapshot ?& ARRAY[
           'balance','equity','floating_pnl','used_margin',
           'free_margin','pending_margin','margin_level'
       ]) THEN
        RAISE EXCEPTION 'Liquidation sync identity or snapshot is incomplete';
    END IF;

    IF pg_catalog.jsonb_typeof(v_snapshot->'balance') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'equity') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'floating_pnl') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'used_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'free_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'pending_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'margin_level') <> 'null' THEN
        RAISE EXCEPTION 'Liquidation snapshot has invalid values';
    END IF;

    v_balance := (v_snapshot->>'balance')::numeric;
    v_equity := (v_snapshot->>'equity')::numeric;
    v_floating_pnl := (v_snapshot->>'floating_pnl')::numeric;
    v_used_margin := (v_snapshot->>'used_margin')::numeric;
    v_free_margin := (v_snapshot->>'free_margin')::numeric;
    v_pending_margin := (v_snapshot->>'pending_margin')::numeric;
    v_margin_level := NULL;

    SELECT * INTO v_receipt
    FROM public.liquidation_events
    WHERE request_id = v_request_id;

    IF FOUND THEN
        IF v_receipt.user_id = v_user_id
           AND v_receipt.account_id = v_account_id
           AND v_receipt.payload = p_sync_payload
           AND v_receipt.status = 'completed' THEN
            RETURN v_receipt.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Liquidation request ID already used with different data';
    END IF;

    -- Global account-level lock; no per-order liquidation fan-out.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE id = v_account_id AND user_id = v_user_id
    FOR UPDATE;

    IF NOT FOUND OR NOT v_account.is_active
       OR v_account.liquidation_status NOT IN ('active','liquidating') THEN
        RAISE EXCEPTION 'Account is unavailable for liquidation synchronization';
    END IF;

    SELECT * INTO v_receipt
    FROM public.liquidation_events
    WHERE request_id = v_request_id;

    IF FOUND THEN
        IF v_receipt.user_id = v_user_id
           AND v_receipt.account_id = v_account_id
           AND v_receipt.payload = p_sync_payload
           AND v_receipt.status = 'completed' THEN
            RETURN v_receipt.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Liquidation request ID already used with different data';
    END IF;

    IF v_account.account_version <> v_expected_account_version THEN
        RAISE EXCEPTION 'Account version conflict: expected %, current %',
            v_expected_account_version, v_account.account_version;
    END IF;

    SELECT count(*) INTO v_active_count
    FROM public.orders
    WHERE account_id = v_account_id AND user_id = v_user_id
      AND status IN ('open','pending');

    v_payload_count := jsonb_array_length(v_orders);
    IF v_active_count <> v_payload_count THEN
        RAISE EXCEPTION 'Liquidation payload must contain every active order exactly once';
    END IF;

    -- Lock all active orders in deterministic order before validating/updating them.
    PERFORM 1
    FROM public.orders
    WHERE account_id = v_account_id AND user_id = v_user_id
      AND status IN ('open','pending')
    ORDER BY id
    FOR UPDATE;

    FOR v_item IN SELECT value FROM jsonb_array_elements(v_orders)
    LOOP
        IF pg_catalog.jsonb_typeof(v_item) <> 'object'
           OR NOT (v_item ?& ARRAY[
               'id','account_id','user_id','symbol','side','order_type','size',
               'status','leverage','margin','commission','pnl','version',
               'liquidation_id'
           ]) THEN
            RAISE EXCEPTION 'Liquidation order item is incomplete';
        END IF;

        v_order := pg_catalog.jsonb_populate_record(NULL::public.orders, v_item);

        IF v_order.account_id IS DISTINCT FROM v_account_id
           OR v_order.user_id IS DISTINCT FROM v_user_id
           OR v_order.liquidation_id IS DISTINCT FROM v_liquidation_id THEN
            RAISE EXCEPTION 'Liquidation order identity is invalid';
        END IF;

        SELECT * INTO v_old_order
        FROM public.orders
        WHERE id = v_order.id
          AND account_id = v_account_id
          AND user_id = v_user_id
        FOR UPDATE;

        IF NOT FOUND OR v_old_order.status NOT IN ('open','pending')
           OR v_order.version <> v_old_order.version+1 THEN
            RAISE EXCEPTION 'Liquidation order state or version conflict';
        END IF;

        IF v_order.symbol IS DISTINCT FROM v_old_order.symbol
           OR v_order.side IS DISTINCT FROM v_old_order.side
           OR v_order.order_type IS DISTINCT FROM v_old_order.order_type
           OR v_order.size IS DISTINCT FROM v_old_order.size
           OR v_order.leverage IS DISTINCT FROM v_old_order.leverage
           OR v_order.client_request_id IS DISTINCT FROM v_old_order.client_request_id
           OR v_order.margin IS DISTINCT FROM v_old_order.margin
           OR v_order.commission IS DISTINCT FROM v_old_order.commission THEN
            RAISE EXCEPTION 'Liquidation changed immutable order terms';
        END IF;

        IF v_old_order.status = 'open' THEN
            IF v_order.status <> 'closed'
               OR v_order.close_reason <> 'liquidation'
               OR v_order.exit_price IS NULL OR v_order.exit_price <= 0
               OR v_order.closed_at IS NULL
               OR v_order.entry_price IS DISTINCT FROM v_old_order.entry_price
               OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
               OR v_order.take_profit IS DISTINCT FROM v_old_order.take_profit
               OR v_order.stop_loss IS DISTINCT FROM v_old_order.stop_loss
               OR v_order.cancel_reason IS NOT NULL
               OR v_order.reject_reason IS NOT NULL THEN
                RAISE EXCEPTION 'Open liquidation close result is incomplete';
            END IF;

            SELECT * INTO v_instrument
            FROM public.instruments WHERE symbol = v_old_order.symbol;

            IF NOT FOUND OR v_order.exit_price <>
               pg_catalog.round(v_order.exit_price,v_instrument.price_precision) THEN
                RAISE EXCEPTION 'Liquidation exit price violates instrument precision';
            END IF;

            IF v_order.pnl IS DISTINCT FROM pg_catalog.round(
                (CASE WHEN v_old_order.side='buy'
                    THEN v_order.exit_price-v_old_order.entry_price
                    ELSE v_old_order.entry_price-v_order.exit_price
                 END) * v_old_order.size * v_instrument.contract_size,8) THEN
                RAISE EXCEPTION 'Liquidation realized PnL is invalid';
            END IF;

            v_realized_pnl := v_realized_pnl+v_order.pnl;
            v_open_margin := v_open_margin+v_old_order.margin;

            UPDATE public.orders SET
                status='closed',
                exit_price=v_order.exit_price,
                pnl=v_order.pnl,
                close_reason='liquidation',
                cancel_reason=NULL,
                reject_reason=NULL,
                liquidation_id=v_liquidation_id,
                version=v_order.version,
                closed_at=v_order.closed_at,
                execution_request_id=v_order.execution_request_id
            WHERE id=v_order.id;
        ELSE
            IF v_order.status <> 'cancelled'
               OR v_order.cancel_reason <> 'liquidation'
               OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
               OR v_order.entry_price IS DISTINCT FROM v_old_order.entry_price
               OR v_order.exit_price IS NOT NULL
               OR v_order.take_profit IS DISTINCT FROM v_old_order.take_profit
               OR v_order.stop_loss IS DISTINCT FROM v_old_order.stop_loss
               OR v_order.pnl <> 0
               OR v_order.close_reason IS NOT NULL
               OR v_order.reject_reason IS NOT NULL
               OR v_order.closed_at IS NOT NULL THEN
                RAISE EXCEPTION 'Pending liquidation cancellation is incomplete';
            END IF;

            v_pending_margin_total := v_pending_margin_total+v_old_order.margin;

            UPDATE public.orders SET
                status='cancelled',
                cancel_reason='liquidation',
                liquidation_id=v_liquidation_id,
                version=v_order.version,
                execution_request_id=v_order.execution_request_id
            WHERE id=v_order.id;
        END IF;
    END LOOP;

    v_expected_balance := v_account.balance+v_realized_pnl;

    IF v_balance IS DISTINCT FROM v_expected_balance
       OR v_equity IS DISTINCT FROM v_balance
       OR v_floating_pnl <> 0
       OR v_used_margin <> 0
       OR v_pending_margin <> 0
       OR v_free_margin IS DISTINCT FROM v_balance
       OR v_margin_level IS NOT NULL THEN
        RAISE EXCEPTION 'Liquidation account snapshot does not match atomic close/cancel results';
    END IF;

    IF v_account.used_margin IS DISTINCT FROM v_open_margin
       OR v_account.pending_margin IS DISTINCT FROM v_pending_margin_total THEN
        RAISE EXCEPTION 'Liquidation released margins do not match the account ledger';
    END IF;

    UPDATE public.trading_accounts SET
        balance=v_balance,
        equity=v_equity,
        floating_pnl=0,
        used_margin=0,
        free_margin=v_free_margin,
        pending_margin=0,
        margin_level=NULL,
        liquidation_status='liquidated',
        liquidated_at=pg_catalog.now(),
        liquidation_id=v_liquidation_id,
        account_version=account_version+1
    WHERE id=v_account_id;

    IF v_account.balance IS DISTINCT FROM v_balance THEN
        INSERT INTO public.balance_history(
            user_id,account_id,old_balance,new_balance,changed_by,reason,order_id,request_id
        ) VALUES (
            v_user_id,v_account_id,v_account.balance,v_balance,NULL,
            'engine_account_liquidation',NULL,v_request_id
        );
    END IF;

    v_result := pg_catalog.jsonb_build_object(
        'request_id',v_request_id,
        'account_id',v_account_id,
        'liquidation_id',v_liquidation_id,
        'event_type','liquidation',
        'account_status','liquidated',
        'account_version',v_account.account_version+1,
        'closed_open_orders',v_active_count - (
            SELECT count(*) FROM public.orders
            WHERE account_id=v_account_id AND user_id=v_user_id
              AND status='cancelled' AND liquidation_id=v_liquidation_id
              AND version > 1
        ),
        'account_snapshot',v_snapshot,
        'idempotent',false
    );

    INSERT INTO public.liquidation_events(
        request_id,user_id,account_id,status,reason,payload,result,
        attempts,max_attempts,created_at,updated_at,completed_at
    ) VALUES (
        v_request_id,v_user_id,v_account_id,'completed','equity_below_zero',
        p_sync_payload,v_result,1,1,pg_catalog.now(),pg_catalog.now(),pg_catalog.now()
    );

    RETURN v_result;
END;
$$;


--
-- Name: FUNCTION sync_engine_liquidation_result_v1(p_sync_payload jsonb); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.sync_engine_liquidation_result_v1(p_sync_payload jsonb) IS 'Atomically persists all liquidation order transitions and the final liquidated account snapshot from the Engine. Allows negative balance only in this liquidation path.';


--
-- Name: sync_engine_order_result_v1(jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sync_engine_order_result_v1(p_sync_payload jsonb) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_request_id uuid;
    v_user_id uuid;
    v_account_id uuid;
    v_expected_account_version bigint;
    v_event_type text;
    v_order_data jsonb;
    v_snapshot jsonb;
    v_order public.orders%ROWTYPE;
    v_old_order public.orders%ROWTYPE;
    v_event public.order_events%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_instrument public.instruments%ROWTYPE;
    v_order_id uuid;
    v_new_balance numeric(24,8);
    v_equity numeric(24,8);
    v_floating_pnl numeric(24,8);
    v_used_margin numeric(24,8);
    v_free_margin numeric(24,8);
    v_pending_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_expected_balance numeric(24,8);
    v_expected_used_margin numeric(24,8);
    v_expected_pending_margin numeric(24,8);
    v_expected_equity numeric(24,8);
    v_expected_free_margin numeric(24,8);
    v_expected_margin_level numeric(24,8);
    v_expected_order_margin numeric(24,8);
    v_expected_commission numeric(24,8);
    v_new_account_version bigint;
    v_result jsonb;
BEGIN
    IF p_sync_payload IS NULL OR pg_catalog.jsonb_typeof(p_sync_payload) <> 'object' THEN
        RAISE EXCEPTION 'Sync payload must be a JSON object';
    END IF;
    IF NOT (p_sync_payload ?& ARRAY[
        'request_id','user_id','account_id','expected_account_version',
        'event_type','order','account_snapshot'
    ]) THEN
        RAISE EXCEPTION 'Sync payload is incomplete';
    END IF;
    IF pg_catalog.jsonb_typeof(p_sync_payload->'request_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'user_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'expected_account_version') <> 'number'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'event_type') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'order') <> 'object'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_snapshot') <> 'object' THEN
        RAISE EXCEPTION 'Sync payload has invalid field types';
    END IF;

    v_request_id := (p_sync_payload->>'request_id')::uuid;
    v_user_id := (p_sync_payload->>'user_id')::uuid;
    v_account_id := (p_sync_payload->>'account_id')::uuid;
    v_expected_account_version := (p_sync_payload->>'expected_account_version')::bigint;
    v_event_type := p_sync_payload->>'event_type';
    v_order_data := p_sync_payload->'order';
    v_snapshot := p_sync_payload->'account_snapshot';

    IF v_request_id IS NULL OR v_user_id IS NULL OR v_account_id IS NULL
       OR v_expected_account_version < 1 THEN
        RAISE EXCEPTION 'Sync identity or account version is invalid';
    END IF;
    IF v_event_type NOT IN ('place_order','modify_order','cancel_order','close_order','reject_pending_order') THEN
        RAISE EXCEPTION 'Unsupported synchronized order event type';
    END IF;
    IF NOT (v_order_data ?& ARRAY[
        'id','account_id','user_id','symbol','side','order_type','size','status',
        'leverage','margin','commission','pnl','version'
    ]) THEN
        RAISE EXCEPTION 'Synchronized order is incomplete';
    END IF;

    v_order := pg_catalog.jsonb_populate_record(NULL::public.orders, v_order_data);
    v_order_id := v_order.id;
    IF v_order_id IS NULL OR v_order.account_id IS DISTINCT FROM v_account_id
       OR v_order.user_id IS DISTINCT FROM v_user_id OR v_order.version < 1 THEN
        RAISE EXCEPTION 'Synchronized order identity or version is invalid';
    END IF;

    IF NOT (v_snapshot ?& ARRAY[
        'balance','equity','floating_pnl','used_margin',
        'free_margin','pending_margin','margin_level'
    ]) THEN
        RAISE EXCEPTION 'Account snapshot is incomplete';
    END IF;
    IF pg_catalog.jsonb_typeof(v_snapshot->'balance') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'equity') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'floating_pnl') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'used_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'free_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'pending_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'margin_level') NOT IN ('number','null') THEN
        RAISE EXCEPTION 'Account snapshot contains invalid values';
    END IF;

    v_new_balance := (v_snapshot->>'balance')::numeric;
    v_equity := (v_snapshot->>'equity')::numeric;
    v_floating_pnl := (v_snapshot->>'floating_pnl')::numeric;
    v_used_margin := (v_snapshot->>'used_margin')::numeric;
    v_free_margin := (v_snapshot->>'free_margin')::numeric;
    v_pending_margin := (v_snapshot->>'pending_margin')::numeric;
    IF v_snapshot->'margin_level' = 'null'::jsonb THEN
        v_margin_level := NULL;
    ELSE
        v_margin_level := (v_snapshot->>'margin_level')::numeric;
    END IF;

    SELECT * INTO v_event FROM public.order_events WHERE request_id = v_request_id;
    IF FOUND THEN
        IF v_event.status='completed'
           AND v_event.user_id = v_user_id AND v_event.event_type = v_event_type
           AND v_event.order_id = v_order_id AND v_event.payload = p_sync_payload THEN
            RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent', true);
        ELSIF v_event.status='pending'
           AND v_event.user_id=v_user_id
           AND v_event.event_type='place_order'
           AND v_event.order_id IS NULL
           AND v_event.payload->>'request_id'=v_request_id::text
           AND v_event.payload->>'user_id'=v_user_id::text
           AND v_event.payload->>'account_id'=v_account_id::text
           AND v_event.payload->>'operation'='place_order'
           AND v_event.payload->>'symbol'=v_order.symbol
           AND v_event.payload->>'side'=v_order.side
           AND v_event.payload->>'order_type'=v_order.order_type
           AND (v_event.payload->>'size')::numeric=v_order.size
           AND (v_event.payload->>'pending_price')::numeric IS NOT DISTINCT FROM v_order.pending_price
           AND (v_event.payload->>'stop_loss')::numeric IS NOT DISTINCT FROM v_order.stop_loss
           AND (v_event.payload->>'take_profit')::numeric IS NOT DISTINCT FROM v_order.take_profit
           AND v_order.client_request_id=v_request_id::text THEN
            NULL;
        ELSE
            RAISE EXCEPTION 'Request ID already used with different synchronized data';
        END IF;
    END IF;

    -- Lock order is Account -> Order -> Event.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE id = v_account_id AND user_id = v_user_id
    FOR UPDATE;
    IF NOT FOUND OR NOT v_account.is_active
       OR v_account.liquidation_status <> 'active' THEN
        RAISE EXCEPTION 'Trading account is unavailable for order synchronization';
    END IF;

    SELECT * INTO v_event FROM public.order_events WHERE request_id = v_request_id;
    IF FOUND THEN
        IF v_event.status='completed'
           AND v_event.user_id = v_user_id AND v_event.event_type = v_event_type
           AND v_event.order_id = v_order_id AND v_event.payload = p_sync_payload THEN
            RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent', true);
        ELSIF v_event.status='pending'
           AND v_event.user_id=v_user_id
           AND v_event.event_type='place_order'
           AND v_event.order_id IS NULL
           AND v_event.payload->>'request_id'=v_request_id::text
           AND v_event.payload->>'user_id'=v_user_id::text
           AND v_event.payload->>'account_id'=v_account_id::text
           AND v_event.payload->>'operation'='place_order'
           AND v_event.payload->>'symbol'=v_order.symbol
           AND v_event.payload->>'side'=v_order.side
           AND v_event.payload->>'order_type'=v_order.order_type
           AND (v_event.payload->>'size')::numeric=v_order.size
           AND (v_event.payload->>'pending_price')::numeric IS NOT DISTINCT FROM v_order.pending_price
           AND (v_event.payload->>'stop_loss')::numeric IS NOT DISTINCT FROM v_order.stop_loss
           AND (v_event.payload->>'take_profit')::numeric IS NOT DISTINCT FROM v_order.take_profit
           AND v_order.client_request_id=v_request_id::text THEN
            NULL;
        ELSE
            RAISE EXCEPTION 'Request ID already used with different synchronized data';
        END IF;
    END IF;

    IF v_account.account_version <> v_expected_account_version THEN
        RAISE EXCEPTION 'Account version conflict: expected %, current %',
            v_expected_account_version, v_account.account_version;
    END IF;
    IF v_order.leverage <> v_account.leverage OR v_order.margin < 0
       OR v_order.commission < 0 OR v_order.size <= 0 THEN
        RAISE EXCEPTION 'Synchronized order financial fields are invalid';
    END IF;

    SELECT * INTO v_instrument FROM public.instruments WHERE symbol = v_order.symbol;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Synchronized order instrument does not exist';
    END IF;

    IF (v_order.pending_price IS NOT NULL AND
        v_order.pending_price <> pg_catalog.round(v_order.pending_price,v_instrument.price_precision))
       OR (v_order.entry_price IS NOT NULL AND
        v_order.entry_price <> pg_catalog.round(v_order.entry_price,v_instrument.price_precision))
       OR (v_order.exit_price IS NOT NULL AND
        v_order.exit_price <> pg_catalog.round(v_order.exit_price,v_instrument.price_precision))
       OR (v_order.take_profit IS NOT NULL AND
        v_order.take_profit <> pg_catalog.round(v_order.take_profit,v_instrument.price_precision))
       OR (v_order.stop_loss IS NOT NULL AND
        v_order.stop_loss <> pg_catalog.round(v_order.stop_loss,v_instrument.price_precision)) THEN
        RAISE EXCEPTION 'Order price violates instrument precision';
    END IF;

    IF v_event_type = 'place_order' THEN
        IF EXISTS (SELECT 1 FROM public.orders WHERE id = v_order_id) THEN
            RAISE EXCEPTION 'New order id already exists';
        END IF;
        IF v_order.version <> 1 OR v_order.status NOT IN ('open','pending','rejected') THEN
            RAISE EXCEPTION 'New order has an invalid initial status or version';
        END IF;
        IF NOT v_instrument.enabled THEN
            RAISE EXCEPTION 'Instrument is disabled';
        END IF;
        IF v_order.size < v_instrument.min_size OR v_order.size > v_instrument.max_size
           OR pg_catalog.mod(v_order.size-v_instrument.min_size,v_instrument.step_size) <> 0 THEN
            RAISE EXCEPTION 'Order size violates instrument limits';
        END IF;

        IF v_order.status = 'open' THEN
            IF v_order.order_type <> 'market' OR v_order.entry_price IS NULL THEN
                RAISE EXCEPTION 'Only a market order with an entry price can open immediately';
            END IF;
            v_expected_order_margin := pg_catalog.round(
                v_order.size*v_instrument.contract_size*v_order.entry_price/v_order.leverage,8);
            v_expected_commission := pg_catalog.round(
                (v_order.size/v_instrument.step_size)*0.40,8);
            v_expected_balance := v_account.balance-v_expected_commission;
            v_expected_used_margin := v_account.used_margin+v_expected_order_margin;
            v_expected_pending_margin := v_account.pending_margin;
        ELSIF v_order.status = 'pending' THEN
            IF v_order.order_type NOT IN ('limit','stop') OR v_order.pending_price IS NULL THEN
                RAISE EXCEPTION 'Pending order requires a limit/stop type and pending price';
            END IF;
            v_expected_order_margin := pg_catalog.round(
                v_order.size*v_instrument.contract_size*v_order.pending_price/v_order.leverage,8);
            v_expected_commission := 0;
            v_expected_balance := v_account.balance;
            v_expected_used_margin := v_account.used_margin;
            v_expected_pending_margin := v_account.pending_margin+v_expected_order_margin;
        ELSE
            IF v_order.reject_reason IS NULL THEN
                RAISE EXCEPTION 'Rejected order requires a reject reason';
            END IF;
            v_expected_order_margin := 0;
            v_expected_commission := 0;
            v_expected_balance := v_account.balance;
            v_expected_used_margin := v_account.used_margin;
            v_expected_pending_margin := v_account.pending_margin;
        END IF;
        IF v_order.margin IS DISTINCT FROM v_expected_order_margin
           OR v_order.commission IS DISTINCT FROM v_expected_commission THEN
            RAISE EXCEPTION 'Order margin or commission does not match the trading contract';
        END IF;

        INSERT INTO public.orders(
            id,account_id,user_id,symbol,side,order_type,size,status,
            pending_price,entry_price,exit_price,take_profit,stop_loss,
            leverage,margin,commission,pnl,close_reason,cancel_reason,reject_reason,
            client_request_id,version,liquidation_id,filled_at,closed_at,execution_request_id
        ) VALUES (
            v_order.id,v_order.account_id,v_order.user_id,v_order.symbol,v_order.side,
            v_order.order_type,v_order.size,v_order.status,v_order.pending_price,
            v_order.entry_price,v_order.exit_price,v_order.take_profit,v_order.stop_loss,
            v_order.leverage,v_order.margin,v_order.commission,v_order.pnl,
            v_order.close_reason,v_order.cancel_reason,v_order.reject_reason,
            v_order.client_request_id,v_order.version,v_order.liquidation_id,
            v_order.filled_at,v_order.closed_at,v_order.execution_request_id
        );
    ELSE
        SELECT * INTO v_old_order FROM public.orders
        WHERE id=v_order_id AND account_id=v_account_id AND user_id=v_user_id
        FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Target order does not exist for this account';
        END IF;
        IF v_order.version <> v_old_order.version+1 THEN
            RAISE EXCEPTION 'Order version conflict';
        END IF;
        IF v_order.account_id IS DISTINCT FROM v_old_order.account_id
           OR v_order.user_id IS DISTINCT FROM v_old_order.user_id
           OR v_order.symbol IS DISTINCT FROM v_old_order.symbol
           OR v_order.side IS DISTINCT FROM v_old_order.side
           OR v_order.order_type IS DISTINCT FROM v_old_order.order_type
           OR v_order.leverage IS DISTINCT FROM v_old_order.leverage
           OR v_order.client_request_id IS DISTINCT FROM v_old_order.client_request_id THEN
            RAISE EXCEPTION 'Order identity and execution terms are immutable';
        END IF;

        IF v_event_type = 'modify_order' THEN
            IF NOT v_instrument.enabled OR v_old_order.status NOT IN ('open','pending')
               OR v_order.status IS DISTINCT FROM v_old_order.status THEN
                RAISE EXCEPTION 'Only enabled active orders can be modified';
            END IF;
            IF v_order.entry_price IS DISTINCT FROM v_old_order.entry_price
               OR v_order.exit_price IS DISTINCT FROM v_old_order.exit_price
               OR v_order.pnl IS DISTINCT FROM v_old_order.pnl
               OR v_order.commission IS DISTINCT FROM v_old_order.commission
               OR v_order.filled_at IS DISTINCT FROM v_old_order.filled_at
               OR v_order.closed_at IS DISTINCT FROM v_old_order.closed_at THEN
                RAISE EXCEPTION 'Modify operation changed execution fields';
            END IF;
            IF v_old_order.status = 'open' THEN
                IF v_order.size IS DISTINCT FROM v_old_order.size THEN
                    RAISE EXCEPTION 'Open-order modification cannot change size';
                END IF;
                IF v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
                   OR v_order.margin IS DISTINCT FROM v_old_order.margin THEN
                    RAISE EXCEPTION 'Open-order modification cannot change pending price or margin';
                END IF;
                v_expected_used_margin := v_account.used_margin;
                v_expected_pending_margin := v_account.pending_margin;
            ELSE
                IF v_order.size < v_instrument.min_size
                   OR v_order.size > v_instrument.max_size
                   OR pg_catalog.mod(v_order.size-v_instrument.min_size,v_instrument.step_size) <> 0 THEN
                    RAISE EXCEPTION 'Modified pending-order size violates instrument limits';
                END IF;
                IF v_order.pending_price IS NULL THEN
                    RAISE EXCEPTION 'Pending-order modification requires pending price';
                END IF;
                v_expected_order_margin := pg_catalog.round(
                    v_order.size*v_instrument.contract_size*v_order.pending_price/v_order.leverage,8);
                IF v_order.margin IS DISTINCT FROM v_expected_order_margin THEN
                    RAISE EXCEPTION 'Modified pending-order margin is invalid';
                END IF;
                v_expected_used_margin := v_account.used_margin;
                v_expected_pending_margin := v_account.pending_margin-v_old_order.margin+v_order.margin;
            END IF;
            v_expected_balance := v_account.balance;
        ELSIF v_event_type = 'cancel_order' THEN
            IF v_old_order.status <> 'pending' OR v_order.status <> 'cancelled'
               OR v_order.cancel_reason IS NULL THEN
                RAISE EXCEPTION 'Only a pending order with a cancel reason can be cancelled';
            END IF;
            IF v_order.margin IS DISTINCT FROM v_old_order.margin
               OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price THEN
                RAISE EXCEPTION 'Cancellation cannot rewrite the original order terms';
            END IF;
            v_expected_balance := v_account.balance;
            v_expected_used_margin := v_account.used_margin;
            v_expected_pending_margin := v_account.pending_margin-v_old_order.margin;
        ELSIF v_event_type = 'reject_pending_order' THEN
            IF v_old_order.status <> 'pending' OR v_order.status <> 'rejected'
               OR v_order.reject_reason IS DISTINCT FROM 'insufficient_margin'
               OR v_order.margin IS DISTINCT FROM v_old_order.margin
               OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
               OR v_order.exit_price IS NOT NULL
               OR v_order.close_reason IS NOT NULL
               OR v_order.cancel_reason IS NOT NULL
               OR v_order.closed_at IS NOT NULL
               OR v_order.pnl <> 0 THEN
                RAISE EXCEPTION 'Pending order rejection result is incomplete or invalid';
            END IF;
            v_expected_balance := v_account.balance;
            v_expected_used_margin := v_account.used_margin;
            v_expected_pending_margin := v_account.pending_margin-v_old_order.margin;
        ELSE
            IF v_old_order.status <> 'open' OR v_order.status <> 'closed'
               OR v_order.exit_price IS NULL OR v_order.exit_price <= 0
               OR v_order.closed_at IS NULL OR v_order.close_reason IS NULL
               OR v_order.close_reason NOT IN ('manual','take_profit','stop_loss') THEN
                RAISE EXCEPTION 'Close result is incomplete or invalid';
            END IF;
            IF v_order.margin IS DISTINCT FROM v_old_order.margin THEN
                RAISE EXCEPTION 'Close cannot rewrite the original order margin';
            END IF;
            v_expected_balance := v_account.balance+v_order.pnl;
            v_expected_used_margin := v_account.used_margin-v_old_order.margin;
            v_expected_pending_margin := v_account.pending_margin;
        END IF;

        UPDATE public.orders SET
            status=v_order.status,size=v_order.size,pending_price=v_order.pending_price,
            entry_price=v_order.entry_price,exit_price=v_order.exit_price,
            take_profit=v_order.take_profit,stop_loss=v_order.stop_loss,
            margin=v_order.margin,commission=v_order.commission,pnl=v_order.pnl,
            close_reason=v_order.close_reason,cancel_reason=v_order.cancel_reason,
            reject_reason=v_order.reject_reason,version=v_order.version,
            liquidation_id=v_order.liquidation_id,filled_at=v_order.filled_at,
            closed_at=v_order.closed_at,execution_request_id=v_order.execution_request_id
        WHERE id=v_order_id;
    END IF;

    IF v_new_balance IS DISTINCT FROM v_expected_balance
       OR v_used_margin IS DISTINCT FROM v_expected_used_margin
       OR v_pending_margin IS DISTINCT FROM v_expected_pending_margin THEN
        RAISE EXCEPTION 'Account snapshot does not match expected order financial changes';
    END IF;
    IF v_new_balance < 0 OR v_used_margin < 0 OR v_pending_margin < 0 THEN
        RAISE EXCEPTION 'Invalid account snapshot amounts';
    END IF;

    v_expected_equity := v_new_balance+v_floating_pnl;
    v_expected_free_margin := v_expected_equity-v_used_margin-v_pending_margin;
    IF v_equity IS DISTINCT FROM v_expected_equity
       OR v_free_margin IS DISTINCT FROM v_expected_free_margin THEN
        RAISE EXCEPTION 'Invalid equity or free-margin calculation';
    END IF;
    IF v_used_margin = 0 THEN
        IF v_margin_level IS NOT NULL THEN
            RAISE EXCEPTION 'Margin level must be NULL when used margin is zero';
        END IF;
    ELSE
        v_expected_margin_level := pg_catalog.round(v_equity/v_used_margin*100,8);
        IF v_margin_level IS DISTINCT FROM v_expected_margin_level THEN
            RAISE EXCEPTION 'Invalid margin-level calculation';
        END IF;
    END IF;

    UPDATE public.trading_accounts SET
        balance=v_new_balance,equity=v_equity,floating_pnl=v_floating_pnl,
        used_margin=v_used_margin,free_margin=v_free_margin,
        pending_margin=v_pending_margin,margin_level=v_margin_level,
        account_version=account_version+1
    WHERE id=v_account_id;

    IF v_account.balance IS DISTINCT FROM v_new_balance THEN
        INSERT INTO public.balance_history(
            user_id,account_id,old_balance,new_balance,changed_by,reason,order_id,request_id
        ) VALUES (
            v_user_id,v_account_id,v_account.balance,v_new_balance,NULL,
            'engine_order_'||v_event_type,v_order_id,v_request_id
        );
    END IF;

    v_new_account_version := v_account.account_version+1;
    v_result := pg_catalog.jsonb_build_object(
        'request_id',v_request_id,'order_id',v_order_id,'event_type',v_event_type,
        'order_status',v_order.status,'account_version',v_new_account_version,
        'account_snapshot',v_snapshot,'idempotent',false
    );

    UPDATE public.order_events
    SET order_id=v_order_id,event_type=v_event_type,payload=p_sync_payload,
        status='completed',attempts=1,max_attempts=1,result=v_result,
        updated_at=pg_catalog.now(),completed_at=pg_catalog.now(),last_error=NULL
    WHERE request_id=v_request_id AND user_id=v_user_id
      AND event_type='place_order' AND status='pending' AND order_id IS NULL;

    IF NOT FOUND THEN
        INSERT INTO public.order_events(
            request_id,user_id,order_id,event_type,payload,status,attempts,max_attempts,
            result,created_at,updated_at,completed_at
        ) VALUES (
            v_request_id,v_user_id,v_order_id,v_event_type,p_sync_payload,'completed',
            1,1,v_result,pg_catalog.now(),pg_catalog.now(),pg_catalog.now()
        );
    END IF;
    RETURN v_result;
END;
$$;


--
-- Name: sync_engine_pending_fill_v1(jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sync_engine_pending_fill_v1(p_sync_payload jsonb) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
DECLARE
    v_request_id uuid;
    v_user_id uuid;
    v_account_id uuid;
    v_expected_account_version bigint;
    v_order_data jsonb;
    v_snapshot jsonb;
    v_order public.orders%ROWTYPE;
    v_old_order public.orders%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_instrument public.instruments%ROWTYPE;
    v_receipt public.order_events%ROWTYPE;
    v_balance numeric(24,8);
    v_equity numeric(24,8);
    v_floating_pnl numeric(24,8);
    v_used_margin numeric(24,8);
    v_free_margin numeric(24,8);
    v_pending_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_expected_balance numeric(24,8);
    v_expected_used_margin numeric(24,8);
    v_expected_pending_margin numeric(24,8);
    v_expected_equity numeric(24,8);
    v_expected_free_margin numeric(24,8);
    v_expected_margin_level numeric(24,8);
    v_expected_order_margin numeric(24,8);
    v_expected_commission numeric(24,8);
    v_result jsonb;
BEGIN
    IF p_sync_payload IS NULL OR pg_catalog.jsonb_typeof(p_sync_payload) <> 'object'
       OR NOT (p_sync_payload ?& ARRAY[
           'request_id','user_id','account_id','expected_account_version',
           'order','account_snapshot'
       ]) THEN
        RAISE EXCEPTION 'Pending-fill sync payload is incomplete';
    END IF;

    IF pg_catalog.jsonb_typeof(p_sync_payload->'request_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'user_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'expected_account_version') <> 'number'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'order') <> 'object'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_snapshot') <> 'object' THEN
        RAISE EXCEPTION 'Pending-fill sync payload has invalid field types';
    END IF;

    v_request_id := (p_sync_payload->>'request_id')::uuid;
    v_user_id := (p_sync_payload->>'user_id')::uuid;
    v_account_id := (p_sync_payload->>'account_id')::uuid;
    v_expected_account_version := (p_sync_payload->>'expected_account_version')::bigint;
    v_order_data := p_sync_payload->'order';
    v_snapshot := p_sync_payload->'account_snapshot';

    IF v_request_id IS NULL OR v_user_id IS NULL OR v_account_id IS NULL
       OR v_expected_account_version < 1
       OR NOT (v_order_data ?& ARRAY[
           'id','account_id','user_id','symbol','side','order_type','size',
           'status','pending_price','entry_price','take_profit','stop_loss',
           'leverage','margin','commission','pnl','version','filled_at'
       ])
       OR NOT (v_snapshot ?& ARRAY[
           'balance','equity','floating_pnl','used_margin',
           'free_margin','pending_margin','margin_level'
       ]) THEN
        RAISE EXCEPTION 'Pending-fill sync identity or required fields are invalid';
    END IF;

    IF pg_catalog.jsonb_typeof(v_snapshot->'balance') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'equity') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'floating_pnl') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'used_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'free_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'pending_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'margin_level') NOT IN ('number','null') THEN
        RAISE EXCEPTION 'Pending-fill account snapshot contains invalid values';
    END IF;

    v_order := pg_catalog.jsonb_populate_record(NULL::public.orders, v_order_data);
    IF v_order.id IS NULL OR v_order.account_id IS DISTINCT FROM v_account_id
       OR v_order.user_id IS DISTINCT FROM v_user_id THEN
        RAISE EXCEPTION 'Pending-fill order identity is invalid';
    END IF;

    v_balance := (v_snapshot->>'balance')::numeric;
    v_equity := (v_snapshot->>'equity')::numeric;
    v_floating_pnl := (v_snapshot->>'floating_pnl')::numeric;
    v_used_margin := (v_snapshot->>'used_margin')::numeric;
    v_free_margin := (v_snapshot->>'free_margin')::numeric;
    v_pending_margin := (v_snapshot->>'pending_margin')::numeric;
    IF v_snapshot->'margin_level' = 'null'::jsonb THEN
        v_margin_level := NULL;
    ELSE
        v_margin_level := (v_snapshot->>'margin_level')::numeric;
    END IF;

    -- Idempotency receipt lookup. This table is not an order-ingress queue.
    SELECT * INTO v_receipt
    FROM public.order_events
    WHERE request_id = v_request_id;

    IF FOUND THEN
        IF v_receipt.user_id = v_user_id
           AND v_receipt.order_id = v_order.id
           AND v_receipt.event_type = 'pending_fill'
           AND v_receipt.payload = p_sync_payload
           AND v_receipt.status = 'completed' THEN
            RETURN v_receipt.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different sync data';
    END IF;

    -- Global lock order: Account -> Order -> Receipt.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE id = v_account_id AND user_id = v_user_id
    FOR UPDATE;

    IF NOT FOUND OR NOT v_account.is_active
       OR v_account.liquidation_status <> 'active' THEN
        RAISE EXCEPTION 'Trading account is unavailable for pending fill';
    END IF;

    IF v_account.account_version <> v_expected_account_version THEN
        RAISE EXCEPTION 'Account version conflict: expected %, current %',
            v_expected_account_version, v_account.account_version;
    END IF;

    SELECT * INTO v_old_order
    FROM public.orders
    WHERE id = v_order.id
      AND account_id = v_account_id
      AND user_id = v_user_id
    FOR UPDATE;

    IF NOT FOUND OR v_old_order.status <> 'pending'
       OR v_order.status <> 'open'
       OR v_order.version <> v_old_order.version + 1 THEN
        RAISE EXCEPTION 'Pending-fill order transition or version is invalid';
    END IF;

    IF v_order.symbol IS DISTINCT FROM v_old_order.symbol
       OR v_order.side IS DISTINCT FROM v_old_order.side
       OR v_order.order_type IS DISTINCT FROM v_old_order.order_type
       OR v_order.size IS DISTINCT FROM v_old_order.size
       OR v_order.leverage IS DISTINCT FROM v_old_order.leverage
       OR v_order.client_request_id IS DISTINCT FROM v_old_order.client_request_id
       OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
       OR v_order.take_profit IS DISTINCT FROM v_old_order.take_profit
       OR v_order.stop_loss IS DISTINCT FROM v_old_order.stop_loss
       OR v_order.exit_price IS NOT NULL
       OR v_order.closed_at IS NOT NULL
       OR v_order.close_reason IS NOT NULL
       OR v_order.cancel_reason IS NOT NULL
       OR v_order.reject_reason IS NOT NULL
       OR v_order.liquidation_id IS DISTINCT FROM v_old_order.liquidation_id
       OR v_order.execution_request_id IS NULL
       OR v_order.filled_at IS NULL
       OR v_order.entry_price IS NULL
       OR v_order.entry_price <= 0
       OR v_order.pnl <> 0 THEN
        RAISE EXCEPTION 'Pending-fill result changed immutable fields or is incomplete';
    END IF;

    SELECT * INTO v_instrument
    FROM public.instruments
    WHERE symbol = v_order.symbol;

    IF NOT FOUND OR NOT v_instrument.enabled THEN
        RAISE EXCEPTION 'Pending-fill instrument is missing or disabled';
    END IF;

    IF v_order.size < v_instrument.min_size
       OR v_order.size > v_instrument.max_size
       OR pg_catalog.mod(v_order.size-v_instrument.min_size,v_instrument.step_size) <> 0
       OR v_order.leverage <> v_account.leverage THEN
        RAISE EXCEPTION 'Pending-fill size or leverage is invalid';
    END IF;

    IF v_order.entry_price <> pg_catalog.round(v_order.entry_price,v_instrument.price_precision) THEN
        RAISE EXCEPTION 'Pending-fill entry price violates instrument precision';
    END IF;

    v_expected_order_margin := pg_catalog.round(
        v_order.size*v_instrument.contract_size*v_order.entry_price/v_order.leverage,8);
    v_expected_commission := pg_catalog.round(
        (v_order.size/v_instrument.step_size)*0.40,8);

    IF v_order.margin IS DISTINCT FROM v_expected_order_margin
       OR v_order.commission IS DISTINCT FROM v_expected_commission THEN
        RAISE EXCEPTION 'Pending-fill margin or commission is invalid';
    END IF;

    v_expected_balance := v_account.balance-v_expected_commission;
    v_expected_used_margin := v_account.used_margin+v_expected_order_margin;
    v_expected_pending_margin := v_account.pending_margin-v_old_order.margin;

    IF v_expected_pending_margin < 0
       OR v_balance IS DISTINCT FROM v_expected_balance
       OR v_used_margin IS DISTINCT FROM v_expected_used_margin
       OR v_pending_margin IS DISTINCT FROM v_expected_pending_margin THEN
        RAISE EXCEPTION 'Pending-fill account deltas do not match the order transition';
    END IF;

    IF v_balance < 0 OR v_used_margin < 0 OR v_pending_margin < 0 THEN
        RAISE EXCEPTION 'Pending-fill account amounts cannot be negative';
    END IF;

    v_expected_equity := v_balance+v_floating_pnl;
    v_expected_free_margin := v_expected_equity-v_used_margin-v_pending_margin;

    IF v_equity IS DISTINCT FROM v_expected_equity
       OR v_free_margin IS DISTINCT FROM v_expected_free_margin THEN
        RAISE EXCEPTION 'Pending-fill equity or free margin is invalid';
    END IF;

    IF v_used_margin = 0 THEN
        IF v_margin_level IS NOT NULL THEN
            RAISE EXCEPTION 'Margin level must be NULL when used margin is zero';
        END IF;
    ELSE
        v_expected_margin_level := pg_catalog.round(v_equity/v_used_margin*100,8);
        IF v_margin_level IS DISTINCT FROM v_expected_margin_level THEN
            RAISE EXCEPTION 'Pending-fill margin level is invalid';
        END IF;
    END IF;

    UPDATE public.orders SET
        status='open',
        entry_price=v_order.entry_price,
        margin=v_order.margin,
        commission=v_order.commission,
        pnl=0,
        version=v_order.version,
        filled_at=v_order.filled_at,
        execution_request_id=v_order.execution_request_id
    WHERE id=v_order.id;

    UPDATE public.trading_accounts SET
        balance=v_balance,
        equity=v_equity,
        floating_pnl=v_floating_pnl,
        used_margin=v_used_margin,
        free_margin=v_free_margin,
        pending_margin=v_pending_margin,
        margin_level=v_margin_level,
        account_version=account_version+1
    WHERE id=v_account_id;

    IF v_account.balance IS DISTINCT FROM v_balance THEN
        INSERT INTO public.balance_history(
            user_id,account_id,old_balance,new_balance,changed_by,reason,order_id,request_id
        ) VALUES (
            v_user_id,v_account_id,v_account.balance,v_balance,NULL,
            'engine_order_pending_fill',v_order.id,v_request_id
        );
    END IF;

    v_result := pg_catalog.jsonb_build_object(
        'request_id',v_request_id,
        'order_id',v_order.id,
        'event_type','pending_fill',
        'order_status','open',
        'account_version',v_account.account_version+1,
        'account_snapshot',v_snapshot,
        'idempotent',false
    );

    INSERT INTO public.order_events(
        request_id,user_id,order_id,event_type,payload,status,attempts,max_attempts,
        result,created_at,updated_at,completed_at
    ) VALUES (
        v_request_id,v_user_id,v_order.id,'pending_fill',p_sync_payload,'completed',
        1,1,v_result,pg_catalog.now(),pg_catalog.now(),pg_catalog.now()
    );

    RETURN v_result;
END;
$$;


--
-- Name: FUNCTION sync_engine_pending_fill_v1(p_sync_payload jsonb); Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON FUNCTION public.sync_engine_pending_fill_v1(p_sync_payload jsonb) IS 'Atomically synchronizes a locally executed pending-to-open fill and account snapshot. Called only by the Engine service role; request_id is idempotent.';


--
-- Name: sync_profile_email_v2(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sync_profile_email_v2() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO ''
    AS $$
begin
  update public.profiles set email=new.email
  where id=new.id and email is distinct from new.email;
  return new;
end;
$$;


--
-- Name: validate_local_first_order_transition_v1(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.validate_local_first_order_transition_v1() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO ''
    AS $$
DECLARE
  v_contract_size numeric(20,4);
  v_step_size numeric(12,4);
  v_min_size numeric(12,4);
  v_max_size numeric(12,4);
  v_precision smallint;
  v_expected_margin numeric(24,8);
  v_expected_commission numeric(24,8);
  v_expected_pnl numeric(24,8);
BEGIN
  SELECT contract_size,step_size,min_size,max_size,price_precision
    INTO v_contract_size,v_step_size,v_min_size,v_max_size,v_precision
  FROM public.instruments WHERE symbol=NEW.symbol;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Order instrument does not exist';
  END IF;

  IF NEW.size < v_min_size OR NEW.size > v_max_size
     OR pg_catalog.mod(NEW.size-v_min_size,v_step_size) <> 0 THEN
    RAISE EXCEPTION 'Order size violates instrument limits';
  END IF;

  IF (NEW.pending_price IS NOT NULL AND NEW.pending_price <> pg_catalog.round(NEW.pending_price,v_precision))
     OR (NEW.entry_price IS NOT NULL AND NEW.entry_price <> pg_catalog.round(NEW.entry_price,v_precision))
     OR (NEW.exit_price IS NOT NULL AND NEW.exit_price <> pg_catalog.round(NEW.exit_price,v_precision))
     OR (NEW.take_profit IS NOT NULL AND NEW.take_profit <> pg_catalog.round(NEW.take_profit,v_precision))
     OR (NEW.stop_loss IS NOT NULL AND NEW.stop_loss <> pg_catalog.round(NEW.stop_loss,v_precision)) THEN
    RAISE EXCEPTION 'Order price violates instrument precision';
  END IF;

  IF TG_OP='INSERT' THEN
    IF NEW.version <> 1 THEN
      RAISE EXCEPTION 'New order version must be 1';
    END IF;
    IF NEW.status='open' THEN
      IF NEW.order_type <> 'market' OR NEW.entry_price IS NULL THEN
        RAISE EXCEPTION 'An immediately open order must be a market order with entry price';
      END IF;
      v_expected_margin := pg_catalog.round(
        NEW.size*v_contract_size*NEW.entry_price/NEW.leverage,8);
      v_expected_commission := pg_catalog.round((NEW.size/v_step_size)*0.40,8);
    ELSIF NEW.status='pending' THEN
      IF NEW.order_type NOT IN ('limit','stop') OR NEW.pending_price IS NULL
         OR NEW.entry_price IS NOT NULL THEN
        RAISE EXCEPTION 'Pending order requires a limit/stop type and pending price';
      END IF;
      v_expected_margin := pg_catalog.round(
        NEW.size*v_contract_size*NEW.pending_price/NEW.leverage,8);
      v_expected_commission := 0;
    ELSIF NEW.status='rejected' THEN
      IF NEW.reject_reason IS NULL THEN
        RAISE EXCEPTION 'Rejected order requires reject reason';
      END IF;
      v_expected_margin := 0;
      v_expected_commission := 0;
    ELSE
      RAISE EXCEPTION 'A new order cannot start in a terminal state';
    END IF;
    IF NEW.margin IS DISTINCT FROM v_expected_margin
       OR NEW.commission IS DISTINCT FROM v_expected_commission THEN
      RAISE EXCEPTION 'New order margin or commission violates trading contract';
    END IF;
    RETURN NEW;
  END IF;

  IF NEW.version <> OLD.version+1 THEN
    RAISE EXCEPTION 'Order version must increase by exactly one';
  END IF;
  IF NEW.id IS DISTINCT FROM OLD.id
     OR NEW.account_id IS DISTINCT FROM OLD.account_id
     OR NEW.user_id IS DISTINCT FROM OLD.user_id
     OR NEW.symbol IS DISTINCT FROM OLD.symbol
     OR NEW.side IS DISTINCT FROM OLD.side
     OR NEW.order_type IS DISTINCT FROM OLD.order_type
     OR NEW.leverage IS DISTINCT FROM OLD.leverage
     OR NEW.client_request_id IS DISTINCT FROM OLD.client_request_id THEN
    RAISE EXCEPTION 'Order identity and execution terms are immutable';
  END IF;

  IF OLD.status='open' AND NEW.status='open' THEN
    IF NEW.size IS DISTINCT FROM OLD.size
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.exit_price IS DISTINCT FROM OLD.exit_price
       OR NEW.margin IS DISTINCT FROM OLD.margin
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.pnl IS DISTINCT FROM OLD.pnl
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.closed_at IS DISTINCT FROM OLD.closed_at
       OR NEW.close_reason IS DISTINCT FROM OLD.close_reason
       OR NEW.cancel_reason IS DISTINCT FROM OLD.cancel_reason
       OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason
       OR NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id
       OR NEW.execution_request_id IS DISTINCT FROM OLD.execution_request_id THEN
      RAISE EXCEPTION 'Open-order modification may change only SL/TP';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='pending' AND NEW.status='pending' THEN
    IF NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.exit_price IS DISTINCT FROM OLD.exit_price
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.pnl IS DISTINCT FROM OLD.pnl
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.closed_at IS DISTINCT FROM OLD.closed_at
       OR NEW.close_reason IS DISTINCT FROM OLD.close_reason
       OR NEW.cancel_reason IS DISTINCT FROM OLD.cancel_reason
       OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason
       OR NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id
       OR NEW.execution_request_id IS DISTINCT FROM OLD.execution_request_id THEN
      RAISE EXCEPTION 'Pending-order modification changed immutable execution fields';
    END IF;
    v_expected_margin := pg_catalog.round(
      NEW.size*v_contract_size*NEW.pending_price/NEW.leverage,8);
    IF NEW.margin IS DISTINCT FROM v_expected_margin OR NEW.commission <> 0 THEN
      RAISE EXCEPTION 'Modified pending-order margin or commission is invalid';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='pending' AND NEW.status='cancelled' THEN
    IF NEW.cancel_reason IS NULL
       OR NEW.size IS DISTINCT FROM OLD.size
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.exit_price IS DISTINCT FROM OLD.exit_price
       OR NEW.take_profit IS DISTINCT FROM OLD.take_profit
       OR NEW.stop_loss IS DISTINCT FROM OLD.stop_loss
       OR NEW.margin IS DISTINCT FROM OLD.margin
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.pnl IS DISTINCT FROM OLD.pnl
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.closed_at IS DISTINCT FROM OLD.closed_at
       OR NEW.close_reason IS DISTINCT FROM OLD.close_reason
       OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason
       OR NEW.execution_request_id IS DISTINCT FROM OLD.execution_request_id THEN
      RAISE EXCEPTION 'Cancellation changed immutable pending-order fields';
    END IF;
    IF NEW.cancel_reason <> 'liquidation'
       AND NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id THEN
      RAISE EXCEPTION 'Normal cancellation cannot change liquidation id';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='pending' AND NEW.status='rejected' THEN
    IF NEW.reject_reason IS DISTINCT FROM 'insufficient_margin'
       OR NEW.size IS DISTINCT FROM OLD.size
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.exit_price IS NOT NULL
       OR NEW.take_profit IS DISTINCT FROM OLD.take_profit
       OR NEW.stop_loss IS DISTINCT FROM OLD.stop_loss
       OR NEW.margin IS DISTINCT FROM OLD.margin
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.pnl <> 0
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.closed_at IS NOT NULL
       OR NEW.close_reason IS NOT NULL
       OR NEW.cancel_reason IS NOT NULL
       OR NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id
       OR NEW.execution_request_id IS DISTINCT FROM OLD.execution_request_id THEN
      RAISE EXCEPTION 'Rejected pending order changed immutable execution fields';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='open' AND NEW.status='closed' THEN
    IF NEW.exit_price IS NULL OR NEW.closed_at IS NULL
       OR NEW.size IS DISTINCT FROM OLD.size
       OR NEW.close_reason IS NULL
       OR NEW.close_reason NOT IN ('manual','take_profit','stop_loss','liquidation')
       OR NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.take_profit IS DISTINCT FROM OLD.take_profit
       OR NEW.stop_loss IS DISTINCT FROM OLD.stop_loss
       OR NEW.margin IS DISTINCT FROM OLD.margin
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.cancel_reason IS DISTINCT FROM OLD.cancel_reason
       OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason THEN
      RAISE EXCEPTION 'Close changed immutable open-order fields';
    END IF;
    v_expected_pnl := pg_catalog.round(
      (CASE WHEN OLD.side='buy'
        THEN NEW.exit_price-OLD.entry_price
        ELSE OLD.entry_price-NEW.exit_price
      END) * OLD.size * v_contract_size,8);
    IF NEW.pnl IS DISTINCT FROM v_expected_pnl THEN
      RAISE EXCEPTION 'Realized PnL does not match the trading contract';
    END IF;
    IF NEW.close_reason <> 'liquidation'
       AND NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id THEN
      RAISE EXCEPTION 'Normal close cannot change liquidation id';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='pending' AND NEW.status='open' THEN
    IF NEW.entry_price IS NULL OR NEW.filled_at IS NULL
       OR NEW.size IS DISTINCT FROM OLD.size
       OR NEW.exit_price IS NOT NULL OR NEW.closed_at IS NOT NULL
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.take_profit IS DISTINCT FROM OLD.take_profit
       OR NEW.stop_loss IS DISTINCT FROM OLD.stop_loss
       OR NEW.pnl <> 0 OR NEW.close_reason IS NOT NULL
       OR NEW.cancel_reason IS NOT NULL OR NEW.reject_reason IS NOT NULL THEN
      RAISE EXCEPTION 'Pending fill result is incomplete or invalid';
    END IF;
    v_expected_margin := pg_catalog.round(
      NEW.size*v_contract_size*NEW.entry_price/NEW.leverage,8);
    v_expected_commission := pg_catalog.round((NEW.size/v_step_size)*0.40,8);
    IF NEW.margin IS DISTINCT FROM v_expected_margin
       OR NEW.commission IS DISTINCT FROM v_expected_commission THEN
      RAISE EXCEPTION 'Pending fill margin or commission is invalid';
    END IF;
    RETURN NEW;
  END IF;

  RAISE EXCEPTION 'Unsupported order state transition: % -> %',OLD.status,NEW.status;
END;
$$;


--
-- Name: allow_any_operation(text[]); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.allow_any_operation(expected_operations text[]) RETURNS boolean
    LANGUAGE sql STABLE
    AS $$
  WITH current_operation AS (
    SELECT storage.operation() AS raw_operation
  ),
  normalized AS (
    SELECT CASE
      WHEN raw_operation LIKE 'storage.%' THEN substr(raw_operation, 9)
      ELSE raw_operation
    END AS current_operation
    FROM current_operation
  )
  SELECT EXISTS (
    SELECT 1
    FROM normalized n
    CROSS JOIN LATERAL unnest(expected_operations) AS expected_operation
    WHERE expected_operation IS NOT NULL
      AND expected_operation <> ''
      AND n.current_operation = CASE
        WHEN expected_operation LIKE 'storage.%' THEN substr(expected_operation, 9)
        ELSE expected_operation
      END
  );
$$;


--
-- Name: allow_only_operation(text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.allow_only_operation(expected_operation text) RETURNS boolean
    LANGUAGE sql STABLE
    AS $$
  WITH current_operation AS (
    SELECT storage.operation() AS raw_operation
  ),
  normalized AS (
    SELECT
      CASE
        WHEN raw_operation LIKE 'storage.%' THEN substr(raw_operation, 9)
        ELSE raw_operation
      END AS current_operation,
      CASE
        WHEN expected_operation LIKE 'storage.%' THEN substr(expected_operation, 9)
        ELSE expected_operation
      END AS requested_operation
    FROM current_operation
  )
  SELECT CASE
    WHEN requested_operation IS NULL OR requested_operation = '' THEN FALSE
    ELSE COALESCE(current_operation = requested_operation, FALSE)
  END
  FROM normalized;
$$;


--
-- Name: can_insert_object(text, text, uuid, jsonb); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.can_insert_object(bucketid text, name text, owner uuid, metadata jsonb) RETURNS void
    LANGUAGE plpgsql
    AS $$
BEGIN
  INSERT INTO "storage"."objects" ("bucket_id", "name", "owner", "metadata") VALUES (bucketid, name, owner, metadata);
  -- hack to rollback the successful insert
  RAISE sqlstate 'PT200' using
  message = 'ROLLBACK',
  detail = 'rollback successful insert';
END
$$;


--
-- Name: delete_lifecycle_objects(uuid[]); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.delete_lifecycle_objects(object_ids uuid[]) RETURNS TABLE(id uuid, is_delete_marker boolean, metadata jsonb)
    LANGUAGE plpgsql
    AS $$
DECLARE
    object_id uuid;
    deleted_row storage.objects%ROWTYPE;
    deleted_ids uuid[];
    deleted_markers boolean[];
    deleted_metadata jsonb[];
    bulk_deleted boolean := false;
BEGIN
    -- Surface pre-existing deferred violations instead of treating them as blocked rows.
    SET CONSTRAINTS ALL IMMEDIATE;
    PERFORM set_config('storage.allow_delete_query', 'true', true);

    -- One subxact keeps the subxid cache from overflowing; rows return only once it commits.
    BEGIN
        WITH deleted AS (
            DELETE FROM storage.objects AS object_row
              WHERE object_row.id = ANY(object_ids) AND object_row.archived_at IS NOT NULL
              RETURNING object_row.id, object_row.is_delete_marker, object_row.metadata
        )
        SELECT array_agg(deleted.id), array_agg(deleted.is_delete_marker), array_agg(deleted.metadata)
          INTO deleted_ids, deleted_markers, deleted_metadata
          FROM deleted;
        bulk_deleted := true;
    EXCEPTION
        WHEN OTHERS THEN
            -- User triggers may use insufficient_privilege to block a row.
            IF SQLSTATE <> '42501' AND left(SQLSTATE, 2) IN ('08', '40', '42', '53', '55', '57', '58', 'XX') THEN
                RAISE;
            END IF;
    END;
    IF bulk_deleted THEN
        RETURN QUERY SELECT * FROM unnest(deleted_ids, deleted_markers, deleted_metadata);
        RETURN;
    END IF;

    FOREACH object_id IN ARRAY object_ids LOOP
        BEGIN
            DELETE FROM storage.objects AS object_row
              WHERE object_row.id = object_id AND object_row.archived_at IS NOT NULL
              RETURNING object_row.* INTO deleted_row;
            IF FOUND THEN
                id := deleted_row.id;
                is_delete_marker := deleted_row.is_delete_marker;
                metadata := deleted_row.metadata;
                RETURN NEXT;
            END IF;
        EXCEPTION
            WHEN OTHERS THEN
                IF SQLSTATE <> '42501' AND left(SQLSTATE, 2) IN ('08', '40', '42', '53', '55', '57', '58', 'XX') THEN
                    RAISE;
                END IF;
        END;
    END LOOP;
END;
$$;


--
-- Name: enforce_bucket_lifecycle_service_role(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.enforce_bucket_lifecycle_service_role() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
BEGIN
  IF current_user::text IS DISTINCT FROM TG_ARGV[0] THEN
    -- Keep this check AFTER caller RLS accepts the proposed row. The API
    -- recognizes this exact signal after rolling back its permission probe.
    RAISE EXCEPTION 'bucket control columns may only be changed by the configured storage service role'
      USING ERRCODE = 'PST01',
            SCHEMA = TG_TABLE_SCHEMA,
            TABLE = TG_TABLE_NAME,
            CONSTRAINT = TG_NAME;
  END IF;

  RETURN NULL;
END;
$$;


--
-- Name: enforce_bucket_name_length(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.enforce_bucket_name_length() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
begin
    if length(new.name) > 100 then
        raise exception 'bucket name "%" is too long (% characters). Max is 100.', new.name, length(new.name);
    end if;
    return new;
end;
$$;


--
-- Name: enforce_versioning_status_transition(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.enforce_versioning_status_transition() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF NEW.versioning_status = OLD.versioning_status THEN
        RETURN NEW;
    END IF;

    IF NEW.versioning_status = 'DISABLED' OR
       (OLD.versioning_status = 'DISABLED' AND NEW.versioning_status = 'SUSPENDED') THEN
        RAISE EXCEPTION 'Cannot transition bucket versioning status from % to %',
            OLD.versioning_status, NEW.versioning_status;
    END IF;

    RETURN NEW;
END;
$$;


--
-- Name: extension(text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.extension(name text) RETURNS text
    LANGUAGE plpgsql IMMUTABLE
    AS $$
DECLARE
    _parts text[];
    _filename text;
BEGIN
    -- Split on "/" to get path segments
    SELECT string_to_array(name, '/') INTO _parts;
    -- Get the last path segment (the actual filename)
    SELECT _parts[array_length(_parts, 1)] INTO _filename;
    -- Extract extension: reverse, split on '.', then reverse again
    RETURN reverse(split_part(reverse(_filename), '.', 1));
END
$$;


--
-- Name: filename(text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.filename(name text) RETURNS text
    LANGUAGE plpgsql IMMUTABLE
    AS $$
DECLARE
    _parts text[];
BEGIN
    SELECT string_to_array(name, '/') INTO _parts;
    RETURN _parts[array_length(_parts, 1)];
END
$$;


--
-- Name: foldername(text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.foldername(name text) RETURNS text[]
    LANGUAGE plpgsql IMMUTABLE
    AS $$
DECLARE
    _parts text[];
BEGIN
    -- Split on "/" to get path segments
    SELECT string_to_array(name, '/') INTO _parts;
    -- Return everything except the last segment
    RETURN _parts[1 : array_length(_parts,1) - 1];
END
$$;


--
-- Name: get_common_prefix(text, text, text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.get_common_prefix(p_key text, p_prefix text, p_delimiter text) RETURNS text
    LANGUAGE sql IMMUTABLE
    AS $$
SELECT CASE
    WHEN p_delimiter <> ''
         AND position(p_delimiter IN substring(p_key FROM length(p_prefix) + 1)) > 0
    THEN left(
        p_key,
        length(p_prefix)
            + position(p_delimiter IN substring(p_key FROM length(p_prefix) + 1))
            + length(p_delimiter) - 1
    )
    ELSE NULL
END;
$$;


--
-- Name: get_size_by_bucket(text, text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.get_size_by_bucket(noncurrent_versions text DEFAULT 'include'::text, delete_markers text DEFAULT 'include'::text) RETURNS TABLE(size bigint, bucket_id text)
    LANGUAGE plpgsql STABLE
    AS $$
BEGIN
    -- COALESCE first: NULL NOT IN (...) evaluates to NULL (not TRUE), so a
    -- bare NOT IN check silently leaves an explicit NULL argument unreset.
    noncurrent_versions := COALESCE(noncurrent_versions, 'include');
    delete_markers := COALESCE(delete_markers, 'include');
    IF noncurrent_versions NOT IN ('exclude', 'only', 'include') THEN
        noncurrent_versions := 'include';
    END IF;
    IF delete_markers NOT IN ('exclude', 'only', 'include') THEN
        delete_markers := 'include';
    END IF;

    return query
        select sum((metadata->>'size')::bigint)::bigint as size, obj.bucket_id
        from "storage".objects as obj
        where (noncurrent_versions != 'exclude' OR obj.archived_at IS NULL)
          and (noncurrent_versions != 'only' OR obj.archived_at IS NOT NULL)
          and (delete_markers != 'exclude' OR NOT obj.is_delete_marker)
          and (delete_markers != 'only' OR obj.is_delete_marker)
        group by obj.bucket_id;
END
$$;


--
-- Name: list_multipart_uploads_with_delimiter(text, text, text, integer, text, text, text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.list_multipart_uploads_with_delimiter(bucket_id text, prefix_param text, delimiter_param text, max_keys integer DEFAULT 100, next_key_token text DEFAULT ''::text, next_upload_token text DEFAULT ''::text, raw_prefix_param text DEFAULT NULL::text) RETURNS TABLE(key text, id text, created_at timestamp with time zone)
    LANGUAGE sql STABLE
    AS $_$
WITH candidates AS (
    SELECT
        upload.key AS object_key,
        CASE
            WHEN position($3 IN substring(upload.key FROM length(coalesce($7, $2)) + 1)) > 0
            THEN left(
                upload.key,
                length(coalesce($7, $2))
                    + position($3 IN substring(upload.key FROM length(coalesce($7, $2)) + 1))
                    + length($3) - 1
            )
            ELSE upload.key
        END AS result_key,
        upload.id,
        upload.created_at,
        position($3 IN substring(upload.key FROM length(coalesce($7, $2)) + 1)) > 0 AS is_common_prefix
    FROM storage.s3_multipart_uploads AS upload
    WHERE upload.bucket_id = $1
      AND upload.key COLLATE "C" LIKE $2 || '%'
), filtered AS (
    SELECT candidate.*
    FROM candidates AS candidate
    WHERE $5 = ''
       OR candidate.result_key COLLATE "C" > $5
       OR (
           candidate.result_key COLLATE "C" = $5
           AND NOT candidate.is_common_prefix
           AND $6 <> ''
           -- A completed or aborted marker repeats the remaining same-key uploads.
           AND COALESCE(
               (candidate.created_at, candidate.id COLLATE "C") > (
                   SELECT marker.created_at, marker.id COLLATE "C"
                   FROM storage.s3_multipart_uploads AS marker
                   WHERE marker.bucket_id = $1
                     AND marker.key COLLATE "C" = $5
                     AND marker.id = $6
               ),
               TRUE
           )
       )
), ranked AS (
    SELECT
        filtered.*,
        row_number() OVER (
            PARTITION BY filtered.result_key COLLATE "C"
            ORDER BY filtered.created_at, filtered.id COLLATE "C"
        ) AS prefix_rank
    FROM filtered
)
SELECT ranked.result_key, ranked.id, ranked.created_at
FROM ranked
WHERE NOT ranked.is_common_prefix OR ranked.prefix_rank = 1
ORDER BY ranked.result_key COLLATE "C", ranked.created_at, ranked.id COLLATE "C"
LIMIT $4;
$_$;


--
-- Name: list_objects_with_delimiter(text, text, text, integer, text, text, text, text, text, timestamp with time zone, text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.list_objects_with_delimiter(_bucket_id text, prefix_param text, delimiter_param text, max_keys integer DEFAULT 100, start_after text DEFAULT ''::text, next_token text DEFAULT ''::text, sort_order text DEFAULT 'asc'::text, noncurrent_versions text DEFAULT 'exclude'::text, delete_markers text DEFAULT 'exclude'::text, next_token_archived_at timestamp with time zone DEFAULT NULL::timestamp with time zone, next_token_version text DEFAULT ''::text) RETURNS TABLE(name text, id uuid, metadata jsonb, updated_at timestamp with time zone, created_at timestamp with time zone, last_accessed_at timestamp with time zone, version text, archived_at timestamp with time zone, is_delete_marker boolean, is_versioned boolean)
    LANGUAGE plpgsql STABLE
    AS $_$
DECLARE
    v_peek_name TEXT;
    v_current RECORD;
    v_common_prefix TEXT;

    -- Configuration
    v_is_asc BOOLEAN;
    v_prefix TEXT;
    v_start TEXT;
    v_start_relative TEXT;
    v_upper_bound TEXT;
    v_file_batch_size INT;
    v_version_filter TEXT;

    -- true when noncurrent_versions can return >1 row per name; keeps them
    -- ordered most-recent-first and lets pagination resume mid-key
    v_multi_row BOOLEAN;
    v_name_order TEXT;
    v_exact_range_predicate TEXT;
    v_strict_range_predicate TEXT;
    v_inclusive_range_predicate TEXT;

    -- Seek state for the current name. archived_at is normalized to JavaScript's
    -- millisecond precision and version breaks ties within the same millisecond.
    -- Current rows use 'infinity'; NULL means no tiebreak has been established.
    v_next_seek TEXT;
    v_next_seek_at TIMESTAMPTZ;
    v_next_seek_version TEXT;
    v_next_seek_strict BOOLEAN := false;
    v_cursor_is_folder BOOLEAN;
    v_count INT := 0;
    v_previous_seek TEXT;
    v_previous_seek_at TIMESTAMPTZ;
    v_previous_seek_version TEXT;
    v_previous_count INT;

    -- Dynamic SQL for batch query only
    v_batch_query TEXT;
    v_batch_query_strict TEXT;
    v_delete_marker_peek_query TEXT;
    v_delete_marker_peek_query_strict TEXT;

BEGIN
    -- ========================================================================
    -- INITIALIZATION
    -- ========================================================================
    v_is_asc := lower(coalesce(sort_order, 'asc')) = 'asc';
    v_prefix := coalesce(prefix_param, '');
    v_start := CASE WHEN coalesce(next_token, '') <> '' THEN next_token ELSE coalesce(start_after, '') END;
    v_file_batch_size := LEAST(GREATEST(max_keys * 2, 100), 1000);
    v_next_seek_at := NULL;
    v_next_seek_version := '';

    -- COALESCE first: NULL NOT IN (...) evaluates to NULL (not TRUE), so a
    -- bare NOT IN check silently leaves an explicit NULL argument unreset.
    noncurrent_versions := COALESCE(noncurrent_versions, 'exclude');
    delete_markers := COALESCE(delete_markers, 'exclude');
    IF noncurrent_versions NOT IN ('exclude', 'only', 'include') THEN
        noncurrent_versions := 'exclude';
    END IF;
    IF delete_markers NOT IN ('exclude', 'only', 'include') THEN
        delete_markers := 'exclude';
    END IF;

    v_multi_row := noncurrent_versions IN ('only', 'include');
    v_name_order := CASE WHEN v_is_asc THEN 'ASC' ELSE 'DESC' END;

    v_version_filter := '';
    IF noncurrent_versions = 'exclude' THEN
        v_version_filter := v_version_filter || ' AND o.archived_at IS NULL';
    ELSIF noncurrent_versions = 'only' THEN
        v_version_filter := v_version_filter || ' AND o.archived_at IS NOT NULL';
    END IF;
    IF delete_markers = 'exclude' THEN
        v_version_filter := v_version_filter || ' AND NOT o.is_delete_marker';
    ELSIF delete_markers = 'only' THEN
        v_version_filter := v_version_filter || ' AND o.is_delete_marker';
    END IF;

    -- Calculate upper bound for prefix filtering (bytewise, using COLLATE "C")
    IF v_prefix = '' THEN
        v_upper_bound := NULL;
    ELSE
        v_upper_bound := left(v_prefix, -1) || chr(ascii(right(v_prefix, 1)) + 1);
    END IF;

    -- Keep caller-provided cursors inside the requested prefix range.
    IF v_start <> '' AND v_upper_bound IS NOT NULL THEN
        IF v_is_asc THEN
            IF v_start COLLATE "C" < v_prefix COLLATE "C" THEN
                v_start := '';
            ELSIF v_start COLLATE "C" >= v_upper_bound COLLATE "C" THEN
                RETURN;
            END IF;
        ELSE
            IF v_start COLLATE "C" < v_prefix COLLATE "C" THEN
                RETURN;
            ELSIF v_start COLLATE "C" >= v_upper_bound COLLATE "C" THEN
                v_start := '';
            END IF;
        END IF;
    END IF;

    v_start_relative := substring(v_start FROM length(v_prefix) + 1);

    -- Direction affects only the indexed name range and its ordering. Cursor
    -- state transitions and within-key version ordering stay shared.
    IF v_is_asc THEN
        v_exact_range_predicate := 'TRUE';
        v_strict_range_predicate := 'o.name COLLATE "C" > $2';
        v_inclusive_range_predicate := 'o.name COLLATE "C" >= $2';
        IF v_upper_bound IS NOT NULL THEN
            v_exact_range_predicate := 'o.name COLLATE "C" < $3';
            v_strict_range_predicate := v_strict_range_predicate || ' AND o.name COLLATE "C" < $3';
            v_inclusive_range_predicate := v_inclusive_range_predicate || ' AND o.name COLLATE "C" < $3';
        END IF;
    ELSE
        v_exact_range_predicate := 'TRUE';
        v_strict_range_predicate := 'o.name COLLATE "C" < $2';
        v_inclusive_range_predicate := 'o.name COLLATE "C" < $2';
        IF v_prefix <> '' THEN
            v_exact_range_predicate := 'o.name COLLATE "C" >= $3';
            v_strict_range_predicate := v_strict_range_predicate || ' AND o.name COLLATE "C" >= $3';
            v_inclusive_range_predicate := v_inclusive_range_predicate || ' AND o.name COLLATE "C" >= $3';
        END IF;
    END IF;

    -- Build batch query (dynamic SQL - called infrequently, amortized over many rows)
    -- The multi-row order matches the externally serialized cursor exactly:
    -- archived_at at millisecond precision, then version as the final tiebreak.
    --
    -- When v_multi_row, the seek is a keyset tuple comparison ("name > $2 OR
    -- (name = $2 AND tiebreak)") - Postgres won't split that OR into indexable
    -- form (confirmed even with fully literal values), so as one WHERE clause
    -- it forces a full bucket scan filtered row-by-row. Splitting it into two
    -- independently-indexable branches (exact name match with the tiebreak
    -- filter, vs. strictly-past names) combined with UNION ALL lets each
    -- branch keep name as a real index condition; the outer ORDER BY/LIMIT
    -- re-merges them into the same page the single query used to produce.
    IF v_multi_row THEN
        v_batch_query := format(
            $sql$
            SELECT *
            FROM (
                (
                    SELECT o.name, o.id, o.updated_at, o.created_at,
                           o.last_accessed_at, o.metadata, o.version,
                           o.archived_at, o.is_delete_marker, o.is_versioned
                    FROM storage.objects o
                    WHERE o.bucket_id = $1
                      AND o.name COLLATE "C" = $2
                      AND %s
                      AND NOT $7::boolean
                      AND (
                          $5::timestamptz IS NULL
                          OR COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) < $5
                          OR (
                              COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) = $5
                              AND COALESCE(o.version, '') > $6
                          )
                      )
                      %s
                    ORDER BY
                        COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) DESC,
                        COALESCE(o.version, '') ASC
                    LIMIT $4
                )
                UNION ALL
                (
                    SELECT o.name, o.id, o.updated_at, o.created_at,
                           o.last_accessed_at, o.metadata, o.version,
                           o.archived_at, o.is_delete_marker, o.is_versioned
                    FROM storage.objects o
                    WHERE o.bucket_id = $1
                      AND %s
                      %s
                    ORDER BY
                        o.name COLLATE "C" %s,
                        COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) DESC,
                        COALESCE(o.version, '') ASC
                    LIMIT $4
                )
            ) sub
            ORDER BY
                sub.name COLLATE "C" %s,
                COALESCE(date_trunc('milliseconds', sub.archived_at), 'infinity'::timestamptz) DESC,
                COALESCE(sub.version, '') ASC
            LIMIT $4
            $sql$,
            v_exact_range_predicate,
            v_version_filter,
            v_strict_range_predicate,
            v_version_filter,
            v_name_order,
            v_name_order
        );
    ELSE
        v_batch_query := format(
            $sql$
            SELECT o.name, o.id, o.updated_at, o.created_at,
                   o.last_accessed_at, o.metadata, o.version,
                   o.archived_at, o.is_delete_marker, o.is_versioned
            FROM storage.objects o
            WHERE o.bucket_id = $1
              AND %s
              %s
            ORDER BY o.name COLLATE "C" %s, o.archived_at DESC
            LIMIT $4
            $sql$,
            v_inclusive_range_predicate,
            v_version_filter,
            v_name_order
        );

        -- Strict counterpart of the query above: used once the single-row
        -- ASC batch advance (below) has left v_next_seek pointing at the
        -- last row already emitted, so an inclusive predicate would
        -- re-match it forever. Only single-row mode ever sets strict mode,
        -- so this variant is never needed when v_multi_row.
        v_batch_query_strict := format(
            $sql$
            SELECT o.name, o.id, o.updated_at, o.created_at,
                   o.last_accessed_at, o.metadata, o.version,
                   o.archived_at, o.is_delete_marker, o.is_versioned
            FROM storage.objects o
            WHERE o.bucket_id = $1
              AND %s
              %s
            ORDER BY o.name COLLATE "C" %s, o.archived_at DESC
            LIMIT $4
            $sql$,
            v_strict_range_predicate,
            v_version_filter,
            v_name_order
        );
    END IF;

    -- The static peek predicates cannot use the partial delete-marker index
    -- once PL/pgSQL switches to a generic plan because whether
    -- is_delete_marker is required remains parameter-dependent. Reuse the
    -- already-specialized batch query with a one-row limit for this sparse
    -- filter so the plan sees a literal `o.is_delete_marker` predicate.
    IF delete_markers = 'only' THEN
        v_delete_marker_peek_query :=
            'SELECT marker_page.name FROM (' || v_batch_query || ') marker_page LIMIT 1';
        IF NOT v_multi_row THEN
            v_delete_marker_peek_query_strict :=
                'SELECT marker_page.name FROM (' || v_batch_query_strict || ') marker_page LIMIT 1';
        END IF;
    END IF;

    -- ========================================================================
    -- SEEK INITIALIZATION: Determine starting position
    -- ========================================================================
    IF v_start = '' THEN
        IF v_is_asc THEN
            v_next_seek := v_prefix;
        ELSE
            -- DESC without cursor performs one specialized initial seek so
            -- partial current-version and delete-marker indexes remain available.
            EXECUTE format(
                'SELECT o.name FROM storage.objects o WHERE o.bucket_id = $1%s%s ORDER BY o.name COLLATE "C" DESC LIMIT 1',
                CASE WHEN v_upper_bound IS NOT NULL
                    THEN ' AND o.name COLLATE "C" >= $2 AND o.name COLLATE "C" < $3'
                    ELSE ''
                END,
                v_version_filter
            )
            INTO v_next_seek
            USING _bucket_id, v_prefix, v_upper_bound;

            IF v_next_seek IS NOT NULL THEN
                v_next_seek := v_next_seek || delimiter_param;
            ELSE
                RETURN;
            END IF;
        END IF;
    ELSE
        -- Folder continuation tokens retain their trailing delimiter. A
        -- delimiter-less startAfter is always a literal key boundary.
        v_cursor_is_folder := delimiter_param <> ''
            AND v_start_relative <> ''
            AND right(v_start_relative, length(delimiter_param)) = delimiter_param;

        IF v_cursor_is_folder THEN
            v_next_seek := CASE
                WHEN right(v_start, length(delimiter_param)) = delimiter_param
                    THEN v_start
                ELSE v_start || delimiter_param
            END;
            IF v_is_asc THEN
                v_next_seek := left(v_next_seek, -1)
                    || chr(ascii(right(v_next_seek, 1)) + 1);
            END IF;
            v_next_seek_strict := NOT v_is_asc;
        ELSE
            -- leaf object: when v_multi_row, stay on v_start with the
            -- caller-supplied tiebreak so a page boundary mid-key resumes
            -- that key's remaining rows instead of skipping them. Truncate
            -- to milliseconds like every other v_next_seek_at assignment -
            -- harmless today since object.ts's cursor always round-trips
            -- through JS Date first, but this shouldn't rely on that.
            IF v_multi_row THEN
                v_next_seek := v_start;
                v_next_seek_at := date_trunc('milliseconds', next_token_archived_at);
                v_next_seek_version := coalesce(next_token_version, '');
                v_next_seek_strict := coalesce(next_token, '') = '';
            ELSIF v_is_asc THEN
                v_next_seek := v_start;
                v_next_seek_strict := true;
            ELSE
                v_next_seek := v_start;
            END IF;
        END IF;
    END IF;

    -- ========================================================================
    -- MAIN LOOP: Hybrid peek-then-batch algorithm
    -- Uses STATIC SQL for peek (hot path) and DYNAMIC SQL for batch
    -- ========================================================================
    LOOP
        EXIT WHEN v_count >= max_keys;

        v_previous_seek := v_next_seek;
        v_previous_seek_at := v_next_seek_at;
        v_previous_seek_version := v_next_seek_version;
        v_previous_count := v_count;

        -- STEP 1: PEEK using STATIC SQL (plan cached, very fast)
        -- v_multi_row is branched here (rather than folded into the WHERE
        -- clause as a bound parameter) so each concrete query keeps an
        -- unconditional seek predicate - once PL/pgSQL switches to its
        -- cached generic plan (after 5 calls), a parameter-gated
        -- "(NOT v_multi_row AND name >= $x) OR (v_multi_row AND ...)"
        -- predicate stops the planner from using name as an index
        -- condition at all, degrading every subsequent peek to a full
        -- index scan filtered row-by-row instead of a bounded range scan.
        -- v_multi_row's seek predicate is a keyset tuple comparison
        -- ("name > x OR (name = x AND tiebreak)") - Postgres does not
        -- split this OR into indexable form even with fully literal
        -- values, so it falls back to a full scan filtered row-by-row.
        -- Splitting it into two independently-indexable branches (exact
        -- name match with the tiebreak filter, vs. strictly-past name)
        -- combined with UNION ALL lets each branch keep name as a real
        -- index condition; the outer ORDER BY/LIMIT picks whichever of
        -- the (at most 2) rows sorts first.
        IF delete_markers = 'only' THEN
            EXECUTE CASE WHEN v_next_seek_strict AND NOT v_multi_row
                THEN v_delete_marker_peek_query_strict
                ELSE v_delete_marker_peek_query
            END
                INTO v_peek_name
                USING _bucket_id, v_next_seek,
                    CASE WHEN v_is_asc THEN COALESCE(v_upper_bound, v_prefix) ELSE v_prefix END,
                    1, v_next_seek_at, v_next_seek_version, v_next_seek_strict;
        ELSIF v_multi_row THEN
            IF v_is_asc THEN
                IF v_upper_bound IS NOT NULL THEN
                    SELECT sub.name INTO v_peek_name FROM (
                        (SELECT o.name FROM storage.objects o
                         WHERE o.bucket_id = _bucket_id AND o.name COLLATE "C" = v_next_seek
                           AND o.name COLLATE "C" < v_upper_bound
                           AND NOT v_next_seek_strict
                           AND (v_next_seek_at IS NULL
                                OR COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) < v_next_seek_at
                                OR (COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) = v_next_seek_at
                                    AND COALESCE(o.version, '') > v_next_seek_version))
                           AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                           AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                           AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                           AND (delete_markers != 'only' OR o.is_delete_marker)
                         ORDER BY COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) DESC, COALESCE(o.version, '') ASC LIMIT 1)
                        UNION ALL
                        (SELECT o.name FROM storage.objects o
                         WHERE o.bucket_id = _bucket_id AND o.name COLLATE "C" > v_next_seek AND o.name COLLATE "C" < v_upper_bound
                           AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                           AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                           AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                           AND (delete_markers != 'only' OR o.is_delete_marker)
                         ORDER BY o.name COLLATE "C" ASC LIMIT 1)
                    ) sub ORDER BY sub.name COLLATE "C" ASC LIMIT 1;
                ELSE
                    SELECT sub.name INTO v_peek_name FROM (
                        (SELECT o.name FROM storage.objects o
                         WHERE o.bucket_id = _bucket_id AND o.name COLLATE "C" = v_next_seek
                           AND NOT v_next_seek_strict
                           AND (v_next_seek_at IS NULL
                                OR COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) < v_next_seek_at
                                OR (COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) = v_next_seek_at
                                    AND COALESCE(o.version, '') > v_next_seek_version))
                           AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                           AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                           AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                           AND (delete_markers != 'only' OR o.is_delete_marker)
                         ORDER BY COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) DESC, COALESCE(o.version, '') ASC LIMIT 1)
                        UNION ALL
                        (SELECT o.name FROM storage.objects o
                         WHERE o.bucket_id = _bucket_id AND o.name COLLATE "C" > v_next_seek
                           AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                           AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                           AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                           AND (delete_markers != 'only' OR o.is_delete_marker)
                         ORDER BY o.name COLLATE "C" ASC LIMIT 1)
                    ) sub ORDER BY sub.name COLLATE "C" ASC LIMIT 1;
                END IF;
            ELSE
                IF v_upper_bound IS NOT NULL THEN
                    SELECT sub.name INTO v_peek_name FROM (
                        (SELECT o.name FROM storage.objects o
                         WHERE o.bucket_id = _bucket_id AND o.name COLLATE "C" = v_next_seek
                           AND o.name COLLATE "C" >= v_prefix
                           AND NOT v_next_seek_strict
                           AND (v_next_seek_at IS NULL
                                OR COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) < v_next_seek_at
                                OR (COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) = v_next_seek_at
                                    AND COALESCE(o.version, '') > v_next_seek_version))
                           AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                           AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                           AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                           AND (delete_markers != 'only' OR o.is_delete_marker)
                         ORDER BY COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) DESC, COALESCE(o.version, '') ASC LIMIT 1)
                        UNION ALL
                        (SELECT o.name FROM storage.objects o
                         WHERE o.bucket_id = _bucket_id AND o.name COLLATE "C" < v_next_seek AND o.name COLLATE "C" >= v_prefix
                           AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                           AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                           AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                           AND (delete_markers != 'only' OR o.is_delete_marker)
                         ORDER BY o.name COLLATE "C" DESC LIMIT 1)
                    ) sub ORDER BY sub.name COLLATE "C" DESC LIMIT 1;
                ELSE
                    SELECT sub.name INTO v_peek_name FROM (
                        (SELECT o.name FROM storage.objects o
                         WHERE o.bucket_id = _bucket_id AND o.name COLLATE "C" = v_next_seek
                           AND NOT v_next_seek_strict
                           AND (v_next_seek_at IS NULL
                                OR COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) < v_next_seek_at
                                OR (COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) = v_next_seek_at
                                    AND COALESCE(o.version, '') > v_next_seek_version))
                           AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                           AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                           AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                           AND (delete_markers != 'only' OR o.is_delete_marker)
                         ORDER BY COALESCE(date_trunc('milliseconds', o.archived_at), 'infinity'::timestamptz) DESC, COALESCE(o.version, '') ASC LIMIT 1)
                        UNION ALL
                        (SELECT o.name FROM storage.objects o
                         WHERE o.bucket_id = _bucket_id AND o.name COLLATE "C" < v_next_seek
                           AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                           AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                           AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                           AND (delete_markers != 'only' OR o.is_delete_marker)
                         ORDER BY o.name COLLATE "C" DESC LIMIT 1)
                    ) sub ORDER BY sub.name COLLATE "C" DESC LIMIT 1;
                END IF;
            END IF;
        ELSE
            -- Single-row mode is always noncurrent_versions='exclude'. Keep
            -- this predicate literal so generic plans use the current index.
            IF v_is_asc THEN
                IF v_next_seek_strict AND v_upper_bound IS NOT NULL THEN
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = _bucket_id
                      AND o.name COLLATE "C" > v_next_seek
                      AND o.name COLLATE "C" < v_upper_bound
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                      AND (delete_markers != 'only' OR o.is_delete_marker)
                    ORDER BY o.name COLLATE "C" ASC LIMIT 1;
                ELSIF v_next_seek_strict THEN
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = _bucket_id
                      AND o.name COLLATE "C" > v_next_seek
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                      AND (delete_markers != 'only' OR o.is_delete_marker)
                    ORDER BY o.name COLLATE "C" ASC LIMIT 1;
                ELSIF v_upper_bound IS NOT NULL THEN
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = _bucket_id
                      AND o.name COLLATE "C" >= v_next_seek
                      AND o.name COLLATE "C" < v_upper_bound
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                      AND (delete_markers != 'only' OR o.is_delete_marker)
                    ORDER BY o.name COLLATE "C" ASC LIMIT 1;
                ELSE
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = _bucket_id
                      AND o.name COLLATE "C" >= v_next_seek
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                      AND (delete_markers != 'only' OR o.is_delete_marker)
                    ORDER BY o.name COLLATE "C" ASC LIMIT 1;
                END IF;
            ELSE
                IF v_upper_bound IS NOT NULL THEN
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = _bucket_id
                      AND o.name COLLATE "C" < v_next_seek
                      AND o.name COLLATE "C" >= v_prefix
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                      AND (delete_markers != 'only' OR o.is_delete_marker)
                    ORDER BY o.name COLLATE "C" DESC LIMIT 1;
                ELSE
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = _bucket_id
                      AND o.name COLLATE "C" < v_next_seek
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                      AND (delete_markers != 'only' OR o.is_delete_marker)
                    ORDER BY o.name COLLATE "C" DESC LIMIT 1;
                END IF;
            END IF;
        END IF;

        EXIT WHEN v_peek_name IS NULL;

        -- STEP 2: Check if this is a FOLDER or FILE
        v_common_prefix := storage.get_common_prefix(v_peek_name, v_prefix, delimiter_param);

        IF v_common_prefix IS NOT NULL THEN
            -- FOLDER: Emit and skip to next folder (no heap access needed)
            name := v_common_prefix;
            id := NULL;
            updated_at := NULL;
            created_at := NULL;
            last_accessed_at := NULL;
            metadata := NULL;
            version := NULL;
            archived_at := NULL;
            is_delete_marker := NULL;
            is_versioned := NULL;
            RETURN NEXT;
            v_count := v_count + 1;

            -- Advance seek past the folder range
            IF v_is_asc THEN
                v_next_seek := left(v_common_prefix, -1)
                    || chr(ascii(right(v_common_prefix, 1)) + 1);
            ELSE
                v_next_seek := v_common_prefix;
            END IF;
            v_next_seek_at := NULL;
            v_next_seek_version := '';
            v_next_seek_strict := NOT v_is_asc;
        ELSE
            -- FILE: Batch fetch using DYNAMIC SQL (overhead amortized over many rows)
            -- For ASC: upper_bound is the exclusive upper limit (< condition)
            -- For DESC: prefix is the inclusive lower limit (>= condition)
            FOR v_current IN EXECUTE CASE WHEN v_next_seek_strict AND NOT v_multi_row THEN v_batch_query_strict ELSE v_batch_query END
                USING _bucket_id, v_next_seek,
                CASE WHEN v_is_asc THEN COALESCE(v_upper_bound, v_prefix) ELSE v_prefix END, v_file_batch_size, v_next_seek_at, v_next_seek_version,
                v_next_seek_strict
            LOOP
                v_common_prefix := storage.get_common_prefix(v_current.name, v_prefix, delimiter_param);

                IF v_common_prefix IS NOT NULL THEN
                    -- Hit a folder: exit batch, let peek handle it. Reset
                    -- strict mode too it may have been set by an earlier
                    -- row in this same batch (see the single-row ASC advance
                    -- below), and v_next_seek here is the folder-triggering
                    -- row's own name, which the next peek must find inclusively.
                    v_next_seek := CASE
                        WHEN v_is_asc THEN v_current.name
                        ELSE v_current.name || delimiter_param
                    END;
                    v_next_seek_at := NULL;
                    v_next_seek_version := '';
                    v_next_seek_strict := false;
                    EXIT;
                END IF;

                -- Emit file
                name := v_current.name;
                id := v_current.id;
                updated_at := v_current.updated_at;
                created_at := v_current.created_at;
                last_accessed_at := v_current.last_accessed_at;
                metadata := v_current.metadata;
                version := v_current.version;
                archived_at := v_current.archived_at;
                is_delete_marker := v_current.is_delete_marker;
                is_versioned := v_current.is_versioned;
                RETURN NEXT;
                v_count := v_count + 1;

                -- when v_multi_row, stay on this name and record its
                -- archived_at as the new tiebreak so remaining rows for the
                -- same key are picked up before moving to the next name
                IF v_multi_row THEN
                    v_next_seek := v_current.name;
                    v_next_seek_at := COALESCE(date_trunc('milliseconds', v_current.archived_at), 'infinity'::timestamptz);
                    v_next_seek_version := COALESCE(v_current.version, '');
                    v_next_seek_strict := false;
                ELSIF v_is_asc THEN
                    -- Appending the delimiter as a fake lexical successor
                    -- would skip a real key like `name || '!'` (or any
                    -- character sorting below the delimiter), which sorts
                    -- between `name` and `name || delimiter`. Track the real
                    -- name and mark the next comparison strict instead.
                    v_next_seek := v_current.name;
                    v_next_seek_strict := true;
                ELSE
                    v_next_seek := v_current.name;
                END IF;

                EXIT WHEN v_count >= max_keys;
            END LOOP;
        END IF;

        IF v_count = v_previous_count
           AND v_next_seek IS NOT DISTINCT FROM v_previous_seek
           AND v_next_seek_at IS NOT DISTINCT FROM v_previous_seek_at
           AND v_next_seek_version IS NOT DISTINCT FROM v_previous_seek_version THEN
            RAISE EXCEPTION 'storage.list_objects_with_delimiter made no progress at seek (%, %, %)',
                v_next_seek, v_next_seek_at, v_next_seek_version;
        END IF;
    END LOOP;
END;
$_$;


--
-- Name: operation(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.operation() RETURNS text
    LANGUAGE plpgsql STABLE
    AS $$
BEGIN
    RETURN current_setting('storage.operation', true);
END;
$$;


--
-- Name: protect_active_lifecycle_states(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.protect_active_lifecycle_states() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM storage.bucket_lifecycle_states
        WHERE bucket_id = OLD.id
          AND NOT (
              continuation IS NULL
              OR (continuation @> '{"continuationVersion": 1}' AND continuation #> '{batch,inFlight}' IS NULL)
          )
    ) THEN
        RAISE EXCEPTION 'update or delete on table "buckets" violates foreign key constraint "bucket_lifecycle_states_bucket_id_fkey" on table "bucket_lifecycle_states"'
            USING ERRCODE = 'foreign_key_violation',
                  DETAIL = format('Key (id)=(%s) is still referenced from table "bucket_lifecycle_states".', OLD.id),
                  SCHEMA = 'storage',
                  TABLE = 'bucket_lifecycle_states',
                  CONSTRAINT = 'bucket_lifecycle_states_bucket_id_fkey';
    END IF;
    RETURN OLD;
END;
$$;


--
-- Name: protect_bucket_control_columns(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.protect_bucket_control_columns() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog'
    AS $$
DECLARE
  configuration_changed boolean;
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.lifecycle_configuration IS NOT NULL
       OR NEW.lifecycle_configuration_generation IS NOT NULL THEN
      IF NOT pg_has_role(current_user, TG_ARGV[0], 'MEMBER') THEN
        RAISE EXCEPTION 'only members of the configured storage service role may insert lifecycle policy state'
          USING ERRCODE = '42501',
                HINT = format(
                  'Insert with both lifecycle columns NULL and configure lifecycle through the Storage API afterward, or insert as a member of %I.',
                  TG_ARGV[0]
                );
      END IF;
    END IF;

    RETURN NEW;
  END IF;

  configuration_changed =
    OLD.lifecycle_configuration IS DISTINCT FROM NEW.lifecycle_configuration
    OR OLD.lifecycle_configuration_generation IS DISTINCT FROM NEW.lifecycle_configuration_generation;

  IF NOT configuration_changed THEN
    RETURN NEW;
  END IF;

  IF NEW.type IS DISTINCT FROM 'STANDARD' THEN
    RAISE EXCEPTION 'bucket versioning and lifecycle controls require a Standard bucket'
      USING ERRCODE = '0A000';
  END IF;

  IF NEW.lifecycle_configuration IS NULL
     AND NEW.lifecycle_configuration_generation IS NULL THEN
    RETURN NEW;
  END IF;

  IF NEW.lifecycle_configuration IS NULL
     OR NEW.lifecycle_configuration_generation IS NULL
     OR OLD.lifecycle_configuration IS NOT DISTINCT FROM NEW.lifecycle_configuration
     OR OLD.lifecycle_configuration_generation IS NOT DISTINCT FROM NEW.lifecycle_configuration_generation THEN
    RAISE EXCEPTION 'a changed lifecycle policy requires a new non-null generation'
      USING ERRCODE = '22023';
  END IF;

  RETURN NEW;
END;
$$;


--
-- Name: protect_delete(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.protect_delete() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    -- Check if storage.allow_delete_query is set to 'true'
    IF COALESCE(current_setting('storage.allow_delete_query', true), 'false') != 'true' THEN
        RAISE EXCEPTION 'Direct deletion from storage tables is not allowed. Use the Storage API instead.'
            USING HINT = 'This prevents accidental data loss from orphaned objects.',
                  ERRCODE = '42501';
    END IF;
    RETURN NULL;
END;
$$;


--
-- Name: reconcile_lifecycle_state(text, boolean); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.reconcile_lifecycle_state(target_bucket_id text, policy_changed boolean) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
DECLARE
    bucket storage.buckets%ROWTYPE;
    active boolean;
    idle boolean;
    state_generation uuid;
BEGIN
    SELECT * INTO bucket FROM storage.buckets WHERE id = target_bucket_id FOR NO KEY UPDATE;
    IF NOT FOUND THEN
        RETURN;
    END IF;

    SELECT continuation IS NULL OR (
               continuation @> '{"continuationVersion": 1}'
               AND continuation #> '{batch,inFlight}' IS NULL
           ), generation
    INTO idle, state_generation
    FROM storage.bucket_lifecycle_states
    WHERE bucket_id = target_bucket_id
    FOR UPDATE;

    IF bucket.lifecycle_configuration IS NULL THEN
        DELETE FROM storage.bucket_lifecycle_states
        WHERE bucket_id = target_bucket_id
          AND idle IS TRUE;

        UPDATE storage.bucket_lifecycle_states
        SET next_run_at = clock_timestamp(), updated_at = clock_timestamp()
        WHERE bucket_id = target_bucket_id
          AND idle IS NOT TRUE;
        RETURN;
    END IF;

    active := bucket.versioning_status <> 'DISABLED'
        AND bucket.lifecycle_configuration @> '{"rules":[{"status":"Enabled"}]}'::jsonb;

    -- The state row records the generation it was reconciled with so callers need not detect
    -- policy changes. Rows without a recorded generation keep their work.
    policy_changed := policy_changed OR (
        state_generation IS NOT NULL AND state_generation <> bucket.lifecycle_configuration_generation
    );

    INSERT INTO storage.bucket_lifecycle_states AS state (bucket_id, generation, next_run_at)
    VALUES (bucket.id, bucket.lifecycle_configuration_generation, CASE WHEN active THEN clock_timestamp() END)
    ON CONFLICT (bucket_id) DO UPDATE
    SET next_run_at = CASE
            WHEN policy_changed THEN
                CASE WHEN active OR idle IS NOT TRUE THEN clock_timestamp() END
            ELSE EXCLUDED.next_run_at
        END,
        generation = EXCLUDED.generation,
        claim_id = CASE WHEN policy_changed AND idle IS TRUE
                        THEN NULL ELSE state.claim_id END,
        claim_until = CASE WHEN policy_changed AND idle IS TRUE
                           THEN NULL ELSE state.claim_until END,
        continuation = CASE WHEN policy_changed AND idle IS TRUE
                            THEN NULL ELSE state.continuation END,
        failure_count = CASE WHEN policy_changed AND idle IS TRUE
                             THEN 0 ELSE state.failure_count END,
        last_error = CASE WHEN policy_changed AND idle IS TRUE
                          THEN NULL ELSE state.last_error END,
        updated_at = clock_timestamp()
    WHERE policy_changed OR (state.next_run_at IS NULL AND EXCLUDED.next_run_at IS NOT NULL);
END;
$$;


--
-- Name: search(text, text, integer, integer, integer, text, text, text, text, text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.search(prefix text, bucketname text, limits integer DEFAULT 100, levels integer DEFAULT 1, offsets integer DEFAULT 0, search text DEFAULT ''::text, sortcolumn text DEFAULT 'name'::text, sortorder text DEFAULT 'asc'::text, noncurrent_versions text DEFAULT 'exclude'::text, delete_markers text DEFAULT 'exclude'::text) RETURNS TABLE(name text, id uuid, updated_at timestamp with time zone, created_at timestamp with time zone, last_accessed_at timestamp with time zone, metadata jsonb, version text, archived_at timestamp with time zone, is_delete_marker boolean, is_versioned boolean)
    LANGUAGE plpgsql STABLE
    AS $_$
DECLARE
    v_peek_name TEXT;
    v_current RECORD;
    v_common_prefix TEXT;
    v_delimiter CONSTANT TEXT := '/';

    -- Configuration
    v_limit INT;
    v_prefix TEXT;
    v_prefix_lower TEXT;
    v_prefix_len INT;
    v_prefix_start INT;
    v_combined_levels INT;
    v_is_asc BOOLEAN;
    v_order_by TEXT;
    v_sort_order TEXT;
    v_upper_bound TEXT;
    v_file_batch_size INT;
    v_version_filter TEXT;
    v_multi_row BOOLEAN;

    -- Dynamic SQL for batch query only
    v_batch_query TEXT;
    v_delete_marker_peek_query TEXT;
    v_delete_marker_peek_query_strict TEXT;

    -- Seek state
    v_next_seek TEXT;
    v_next_seek_at TIMESTAMPTZ;
    v_next_seek_version TEXT;
    v_next_seek_strict BOOLEAN := false;
    v_count INT := 0;
    v_skipped INT := 0;
    v_previous_seek TEXT;
    v_previous_seek_at TIMESTAMPTZ;
    v_previous_seek_version TEXT;
    v_previous_count INT;
    v_previous_skipped INT;
BEGIN
    -- ========================================================================
    -- INITIALIZATION
    -- ========================================================================
    v_limit := LEAST(coalesce(limits, 100), 1500);
    v_prefix := coalesce(prefix, '') || coalesce(search, '');
    v_prefix_lower := lower(v_prefix);
    v_prefix_len := length(coalesce(prefix, ''));
    v_prefix_start := coalesce(array_length(string_to_array(coalesce(prefix, ''), v_delimiter), 1), 1);
    v_combined_levels := coalesce(array_length(string_to_array(v_prefix, v_delimiter), 1), 1);
    v_is_asc := lower(coalesce(sortorder, 'asc')) = 'asc';
    v_file_batch_size := LEAST(GREATEST(v_limit * 2, 100), 1000);
    v_next_seek_at := NULL;
    v_next_seek_version := '';

    -- COALESCE first: NULL NOT IN (...) evaluates to NULL (not TRUE), so a
    -- bare NOT IN check silently leaves an explicit NULL argument unreset.
    noncurrent_versions := COALESCE(noncurrent_versions, 'exclude');
    delete_markers := COALESCE(delete_markers, 'exclude');
    IF noncurrent_versions NOT IN ('exclude', 'only', 'include') THEN
        noncurrent_versions := 'exclude';
    END IF;
    IF delete_markers NOT IN ('exclude', 'only', 'include') THEN
        delete_markers := 'exclude';
    END IF;

    v_multi_row := noncurrent_versions IN ('only', 'include');

    v_version_filter := '';
    IF noncurrent_versions = 'exclude' THEN
        v_version_filter := v_version_filter || ' AND o.archived_at IS NULL';
    ELSIF noncurrent_versions = 'only' THEN
        v_version_filter := v_version_filter || ' AND o.archived_at IS NOT NULL';
    END IF;
    IF delete_markers = 'exclude' THEN
        v_version_filter := v_version_filter || ' AND NOT o.is_delete_marker';
    ELSIF delete_markers = 'only' THEN
        v_version_filter := v_version_filter || ' AND o.is_delete_marker';
    END IF;

    -- Validate sort column
    CASE lower(coalesce(sortcolumn, 'name'))
        WHEN 'name' THEN v_order_by := 'name';
        WHEN 'updated_at' THEN v_order_by := 'updated_at';
        WHEN 'created_at' THEN v_order_by := 'created_at';
        WHEN 'last_accessed_at' THEN v_order_by := 'last_accessed_at';
        ELSE v_order_by := 'name';
    END CASE;

    v_sort_order := CASE WHEN v_is_asc THEN 'asc' ELSE 'desc' END;

    -- ========================================================================
    -- NON-NAME SORTING: Use path_tokens approach
    -- ========================================================================
    IF v_order_by != 'name' THEN
        RETURN QUERY EXECUTE format(
            $sql$
            WITH folders AS (
                SELECT array_to_string(path_tokens[$1:$2], '/') AS folder
                FROM storage.objects
                WHERE objects.name ILIKE $3 || '%%'
                  AND bucket_id = $4
                  AND array_length(objects.path_tokens, 1) <> $2
                  AND ($7 != 'exclude' OR objects.archived_at IS NULL)
                  AND ($7 != 'only' OR objects.archived_at IS NOT NULL)
                  AND ($8 != 'exclude' OR NOT objects.is_delete_marker)
                  AND ($8 != 'only' OR objects.is_delete_marker)
                GROUP BY folder
                ORDER BY folder %s
            )
            (SELECT folder AS "name",
                   NULL::uuid AS id,
                   NULL::timestamptz AS updated_at,
                   NULL::timestamptz AS created_at,
                   NULL::timestamptz AS last_accessed_at,
                   NULL::jsonb AS metadata,
                   NULL::text AS version,
                   NULL::timestamptz AS archived_at,
                   NULL::boolean AS is_delete_marker,
                   NULL::boolean AS is_versioned FROM folders)
            UNION ALL
            (SELECT array_to_string(path_tokens[$1:$2], '/') AS "name",
                   id, updated_at, created_at, last_accessed_at, metadata,
                   version, archived_at, is_delete_marker, is_versioned
             FROM storage.objects
             WHERE objects.name ILIKE $3 || '%%'
               AND bucket_id = $4
               AND array_length(objects.path_tokens, 1) = $2
               AND ($7 != 'exclude' OR objects.archived_at IS NULL)
               AND ($7 != 'only' OR objects.archived_at IS NOT NULL)
               AND ($8 != 'exclude' OR NOT objects.is_delete_marker)
               AND ($8 != 'only' OR objects.is_delete_marker)
             -- name, then version, as tiebreaks so two versions of the same
             -- key tying on the sort column still sort deterministically
             ORDER BY %I %s, name COLLATE "C" %s, COALESCE(version, '') %s)
            LIMIT $5 OFFSET $6
            $sql$, v_sort_order, v_order_by, v_sort_order, v_sort_order, v_sort_order
        ) USING v_prefix_start, v_combined_levels, v_prefix, bucketname, v_limit, offsets, noncurrent_versions, delete_markers;
        RETURN;
    END IF;

    -- ========================================================================
    -- NAME SORTING: Hybrid skip-scan with batch optimization
    -- ========================================================================

    -- Calculate upper bound for prefix filtering
    IF v_prefix_lower = '' THEN
        v_upper_bound := NULL;
    ELSIF right(v_prefix_lower, 1) = v_delimiter THEN
        v_upper_bound := left(v_prefix_lower, -1) || chr(ascii(v_delimiter) + 1);
    ELSE
        v_upper_bound := left(v_prefix_lower, -1) || chr(ascii(right(v_prefix_lower, 1)) + 1);
    END IF;

    -- Build a resume-safe batch query. The exact-name branch returns remaining
    -- versions after the current (archived_at, version) boundary; the strict
    -- name branch returns subsequent keys. UNION ALL keeps both predicates
    -- independently indexable.
    IF v_is_asc THEN
        IF v_upper_bound IS NOT NULL THEN
            v_batch_query := 'SELECT * FROM (' ||
                '(SELECT o.name, o.id, o.updated_at, o.created_at, o.last_accessed_at, o.metadata, o.version, o.archived_at, o.is_delete_marker, o.is_versioned FROM storage.objects o ' ||
                'WHERE o.bucket_id = $1 AND lower(o.name) COLLATE "C" = $2 AND ($5::timestamptz IS NULL OR COALESCE(o.archived_at, ''infinity''::timestamptz) < $5 OR (COALESCE(o.archived_at, ''infinity''::timestamptz) = $5 AND COALESCE(o.version, '''') > $6))' ||
                v_version_filter || ' ORDER BY COALESCE(o.archived_at, ''infinity''::timestamptz) DESC, COALESCE(o.version, '''') ASC LIMIT $4) UNION ALL ' ||
                '(SELECT o.name, o.id, o.updated_at, o.created_at, o.last_accessed_at, o.metadata, o.version, o.archived_at, o.is_delete_marker, o.is_versioned FROM storage.objects o ' ||
                'WHERE o.bucket_id = $1 AND lower(o.name) COLLATE "C" > $2 AND lower(o.name) COLLATE "C" < $3' || v_version_filter ||
                ' ORDER BY lower(o.name) COLLATE "C" ASC, COALESCE(o.archived_at, ''infinity''::timestamptz) DESC, COALESCE(o.version, '''') ASC LIMIT $4)' ||
                ') sub ORDER BY lower(sub.name) COLLATE "C" ASC, COALESCE(sub.archived_at, ''infinity''::timestamptz) DESC, COALESCE(sub.version, '''') ASC LIMIT $4';
        ELSE
            v_batch_query := 'SELECT * FROM (' ||
                '(SELECT o.name, o.id, o.updated_at, o.created_at, o.last_accessed_at, o.metadata, o.version, o.archived_at, o.is_delete_marker, o.is_versioned FROM storage.objects o ' ||
                'WHERE o.bucket_id = $1 AND lower(o.name) COLLATE "C" = $2 AND ($5::timestamptz IS NULL OR COALESCE(o.archived_at, ''infinity''::timestamptz) < $5 OR (COALESCE(o.archived_at, ''infinity''::timestamptz) = $5 AND COALESCE(o.version, '''') > $6))' ||
                v_version_filter || ' ORDER BY COALESCE(o.archived_at, ''infinity''::timestamptz) DESC, COALESCE(o.version, '''') ASC LIMIT $4) UNION ALL ' ||
                '(SELECT o.name, o.id, o.updated_at, o.created_at, o.last_accessed_at, o.metadata, o.version, o.archived_at, o.is_delete_marker, o.is_versioned FROM storage.objects o ' ||
                'WHERE o.bucket_id = $1 AND lower(o.name) COLLATE "C" > $2' || v_version_filter ||
                ' ORDER BY lower(o.name) COLLATE "C" ASC, COALESCE(o.archived_at, ''infinity''::timestamptz) DESC, COALESCE(o.version, '''') ASC LIMIT $4)' ||
                ') sub ORDER BY lower(sub.name) COLLATE "C" ASC, COALESCE(sub.archived_at, ''infinity''::timestamptz) DESC, COALESCE(sub.version, '''') ASC LIMIT $4';
        END IF;
    ELSE
        IF v_upper_bound IS NOT NULL THEN
            v_batch_query := 'SELECT * FROM (' ||
                '(SELECT o.name, o.id, o.updated_at, o.created_at, o.last_accessed_at, o.metadata, o.version, o.archived_at, o.is_delete_marker, o.is_versioned FROM storage.objects o ' ||
                'WHERE o.bucket_id = $1 AND lower(o.name) COLLATE "C" = $2 AND ($5::timestamptz IS NULL OR COALESCE(o.archived_at, ''infinity''::timestamptz) < $5 OR (COALESCE(o.archived_at, ''infinity''::timestamptz) = $5 AND COALESCE(o.version, '''') > $6))' ||
                v_version_filter || ' ORDER BY COALESCE(o.archived_at, ''infinity''::timestamptz) DESC, COALESCE(o.version, '''') ASC LIMIT $4) UNION ALL ' ||
                '(SELECT o.name, o.id, o.updated_at, o.created_at, o.last_accessed_at, o.metadata, o.version, o.archived_at, o.is_delete_marker, o.is_versioned FROM storage.objects o ' ||
                'WHERE o.bucket_id = $1 AND lower(o.name) COLLATE "C" < $2 AND lower(o.name) COLLATE "C" >= $3' || v_version_filter ||
                ' ORDER BY lower(o.name) COLLATE "C" DESC, COALESCE(o.archived_at, ''infinity''::timestamptz) DESC, COALESCE(o.version, '''') ASC LIMIT $4)' ||
                ') sub ORDER BY lower(sub.name) COLLATE "C" DESC, COALESCE(sub.archived_at, ''infinity''::timestamptz) DESC, COALESCE(sub.version, '''') ASC LIMIT $4';
        ELSE
            v_batch_query := 'SELECT * FROM (' ||
                '(SELECT o.name, o.id, o.updated_at, o.created_at, o.last_accessed_at, o.metadata, o.version, o.archived_at, o.is_delete_marker, o.is_versioned FROM storage.objects o ' ||
                'WHERE o.bucket_id = $1 AND lower(o.name) COLLATE "C" = $2 AND ($5::timestamptz IS NULL OR COALESCE(o.archived_at, ''infinity''::timestamptz) < $5 OR (COALESCE(o.archived_at, ''infinity''::timestamptz) = $5 AND COALESCE(o.version, '''') > $6))' ||
                v_version_filter || ' ORDER BY COALESCE(o.archived_at, ''infinity''::timestamptz) DESC, COALESCE(o.version, '''') ASC LIMIT $4) UNION ALL ' ||
                '(SELECT o.name, o.id, o.updated_at, o.created_at, o.last_accessed_at, o.metadata, o.version, o.archived_at, o.is_delete_marker, o.is_versioned FROM storage.objects o ' ||
                'WHERE o.bucket_id = $1 AND lower(o.name) COLLATE "C" < $2' || v_version_filter ||
                ' ORDER BY lower(o.name) COLLATE "C" DESC, COALESCE(o.archived_at, ''infinity''::timestamptz) DESC, COALESCE(o.version, '''') ASC LIMIT $4)' ||
                ') sub ORDER BY lower(sub.name) COLLATE "C" DESC, COALESCE(sub.archived_at, ''infinity''::timestamptz) DESC, COALESCE(sub.version, '''') ASC LIMIT $4';
        END IF;
    END IF;

    -- Keep the delete-marker predicate literal so the cached generic
    -- plan can use idx_objects_delete_markers during the main-loop peek.
    IF delete_markers = 'only' THEN
        IF v_multi_row THEN
            v_delete_marker_peek_query :=
                'SELECT marker_page.name FROM (' || v_batch_query || ') marker_page LIMIT 1';
        ELSIF v_is_asc THEN
            -- Two separate literal query strings, not one gated by a bound
            -- boolean: folding "$n AND op1 OR NOT $n AND op2" into a single
            -- query defeats the generic plan's ability to push either
            -- comparison into the index. Branching in PL/pgSQL control flow
            -- instead keeps each query's index condition intact.
            v_delete_marker_peek_query :=
                'SELECT o.name FROM storage.objects o WHERE o.bucket_id = $1 ' ||
                'AND lower(o.name) COLLATE "C" >= $2' ||
                CASE WHEN v_upper_bound IS NOT NULL
                    THEN ' AND lower(o.name) COLLATE "C" < $3'
                    ELSE ''
                END ||
                v_version_filter ||
                ' ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1';
            -- Strict variant: used once the single-row ASC batch advance
            -- (below) has left v_next_seek pointing at the last row already
            -- emitted, so a plain >= would re-match it forever.
            v_delete_marker_peek_query_strict :=
                'SELECT o.name FROM storage.objects o WHERE o.bucket_id = $1 ' ||
                'AND lower(o.name) COLLATE "C" > $2' ||
                CASE WHEN v_upper_bound IS NOT NULL
                    THEN ' AND lower(o.name) COLLATE "C" < $3'
                    ELSE ''
                END ||
                v_version_filter ||
                ' ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1';
        ELSE
            v_delete_marker_peek_query :=
                'SELECT o.name FROM storage.objects o WHERE o.bucket_id = $1 ' ||
                'AND lower(o.name) COLLATE "C" < $2' ||
                CASE WHEN v_upper_bound IS NOT NULL
                    THEN ' AND lower(o.name) COLLATE "C" >= $3'
                    ELSE ''
                END ||
                v_version_filter ||
                ' ORDER BY lower(o.name) COLLATE "C" DESC LIMIT 1';
        END IF;
    END IF;

    -- Initialize seek position
    IF v_is_asc THEN
        v_next_seek := v_prefix_lower;
    ELSE
        -- DESC performs one specialized initial seek so partial current-version
        -- and delete-marker indexes remain available.
        EXECUTE format(
            'SELECT o.name FROM storage.objects o WHERE o.bucket_id = $1%s%s ORDER BY lower(o.name) COLLATE "C" DESC LIMIT 1',
            CASE WHEN v_upper_bound IS NOT NULL
                THEN ' AND lower(o.name) COLLATE "C" >= $2 AND lower(o.name) COLLATE "C" < $3'
                ELSE ''
            END,
            v_version_filter
        )
        INTO v_peek_name
        USING bucketname, v_prefix_lower, v_upper_bound;

        IF v_peek_name IS NOT NULL THEN
            v_next_seek := lower(v_peek_name) || v_delimiter;
        ELSE
            RETURN;
        END IF;
    END IF;

    -- ========================================================================
    -- MAIN LOOP: Hybrid peek-then-batch algorithm
    -- Uses STATIC SQL for peek (hot path) and DYNAMIC SQL for batch and
    -- the delete-marker-only path
    -- ========================================================================
    LOOP
        EXIT WHEN v_count >= v_limit;

        v_previous_seek := v_next_seek;
        v_previous_seek_at := v_next_seek_at;
        v_previous_seek_version := v_next_seek_version;
        v_previous_count := v_count;
        v_previous_skipped := v_skipped;

        -- STEP 1: PEEK
        v_peek_name := NULL;
        IF delete_markers = 'only' THEN
            EXECUTE CASE WHEN v_next_seek_strict
                THEN v_delete_marker_peek_query_strict
                ELSE v_delete_marker_peek_query
            END
                INTO v_peek_name
                USING bucketname, v_next_seek,
                    CASE WHEN v_is_asc THEN COALESCE(v_upper_bound, v_prefix_lower) ELSE v_prefix_lower END,
                    1, v_next_seek_at, v_next_seek_version;
        ELSIF v_multi_row AND v_next_seek_at IS NOT NULL THEN
            SELECT o.name INTO v_peek_name
            FROM storage.objects o
            WHERE o.bucket_id = bucketname
              AND lower(o.name) COLLATE "C" = v_next_seek
              AND (COALESCE(o.archived_at, 'infinity'::timestamptz) < v_next_seek_at
                   OR (COALESCE(o.archived_at, 'infinity'::timestamptz) = v_next_seek_at
                       AND COALESCE(o.version, '') > v_next_seek_version))
              AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
              AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
              AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
              AND (delete_markers != 'only' OR o.is_delete_marker)
            ORDER BY COALESCE(o.archived_at, 'infinity'::timestamptz) DESC,
                     COALESCE(o.version, '') ASC
            LIMIT 1;

            -- The current key is exhausted. Clear its version boundary and
            -- make the following ASC name peek strict. Appending '/' is not a
            -- valid lexical successor because keys ending in characters such
            -- as '!' sort between the exhausted name and name || '/'.
            IF v_peek_name IS NULL THEN
                IF v_is_asc THEN
                    v_next_seek_strict := true;
                END IF;
                v_next_seek_at := NULL;
                v_next_seek_version := '';
            END IF;
        END IF;

        -- Single-row mode is always noncurrent_versions='exclude'. Keep the
        -- current-row predicate literal so generic plans use the current index.
        IF delete_markers != 'only' AND v_peek_name IS NULL AND NOT v_multi_row THEN
            IF v_is_asc THEN
                IF v_next_seek_strict AND v_upper_bound IS NOT NULL THEN
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" > v_next_seek AND lower(o.name) COLLATE "C" < v_upper_bound
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                    ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1;
                ELSIF v_next_seek_strict THEN
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" > v_next_seek
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                    ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1;
                ELSIF v_upper_bound IS NOT NULL THEN
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" >= v_next_seek AND lower(o.name) COLLATE "C" < v_upper_bound
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                    ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1;
                ELSE
                    SELECT o.name INTO v_peek_name FROM storage.objects o
                    WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" >= v_next_seek
                      AND o.archived_at IS NULL
                      AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                    ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1;
                END IF;
            ELSIF v_upper_bound IS NOT NULL THEN
                SELECT o.name INTO v_peek_name FROM storage.objects o
                WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" < v_next_seek AND lower(o.name) COLLATE "C" >= v_prefix_lower
                  AND o.archived_at IS NULL
                  AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                ORDER BY lower(o.name) COLLATE "C" DESC LIMIT 1;
            ELSE
                SELECT o.name INTO v_peek_name FROM storage.objects o
                WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" < v_next_seek
                  AND o.archived_at IS NULL
                  AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                ORDER BY lower(o.name) COLLATE "C" DESC LIMIT 1;
            END IF;
        ELSIF delete_markers != 'only' AND v_peek_name IS NULL AND v_is_asc THEN
            IF v_next_seek_strict AND v_upper_bound IS NOT NULL THEN
                SELECT o.name INTO v_peek_name FROM storage.objects o
                WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" > v_next_seek AND lower(o.name) COLLATE "C" < v_upper_bound
                  AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                  AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                  AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                  AND (delete_markers != 'only' OR o.is_delete_marker)
                ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1;
            ELSIF v_next_seek_strict THEN
                SELECT o.name INTO v_peek_name FROM storage.objects o
                WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" > v_next_seek
                  AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                  AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                  AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                  AND (delete_markers != 'only' OR o.is_delete_marker)
                ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1;
            ELSIF v_upper_bound IS NOT NULL THEN
                SELECT o.name INTO v_peek_name FROM storage.objects o
                WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" >= v_next_seek AND lower(o.name) COLLATE "C" < v_upper_bound
                  AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                  AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                  AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                  AND (delete_markers != 'only' OR o.is_delete_marker)
                ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1;
            ELSE
                SELECT o.name INTO v_peek_name FROM storage.objects o
                WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" >= v_next_seek
                  AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                  AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                  AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                  AND (delete_markers != 'only' OR o.is_delete_marker)
                ORDER BY lower(o.name) COLLATE "C" ASC LIMIT 1;
            END IF;
        ELSIF delete_markers != 'only' AND v_peek_name IS NULL THEN
            IF v_upper_bound IS NOT NULL THEN
                SELECT o.name INTO v_peek_name FROM storage.objects o
                WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" < v_next_seek AND lower(o.name) COLLATE "C" >= v_prefix_lower
                  AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                  AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                  AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                  AND (delete_markers != 'only' OR o.is_delete_marker)
                ORDER BY lower(o.name) COLLATE "C" DESC LIMIT 1;
            ELSE
                SELECT o.name INTO v_peek_name FROM storage.objects o
                WHERE o.bucket_id = bucketname AND lower(o.name) COLLATE "C" < v_next_seek
                  AND (noncurrent_versions != 'exclude' OR o.archived_at IS NULL)
                  AND (noncurrent_versions != 'only' OR o.archived_at IS NOT NULL)
                  AND (delete_markers != 'exclude' OR NOT o.is_delete_marker)
                  AND (delete_markers != 'only' OR o.is_delete_marker)
                ORDER BY lower(o.name) COLLATE "C" DESC LIMIT 1;
            END IF;
        END IF;

        EXIT WHEN v_peek_name IS NULL;

        -- If the peek landed on a different key than we were tracking, any
        -- version boundary belongs to the OLD key and must not leak into the
        -- new one - e.g. the deleteMarkers='only' peek doesn't know or care
        -- whether it's continuing the same key or jumping to a new one, so
        -- it never clears these itself.
        IF lower(v_peek_name) IS DISTINCT FROM v_next_seek THEN
            v_next_seek_at := NULL;
            v_next_seek_version := '';
        END IF;

        -- The peek is authoritative for the next key to process. This is
        -- especially important after exhausting a multi-version key: the
        -- version boundary has been cleared, so executing the batch against
        -- a stale v_next_seek would replay every version of that old key.
        v_next_seek := lower(v_peek_name);
        v_next_seek_strict := false;

        -- STEP 2: Check if this is a FOLDER or FILE
        v_common_prefix := storage.get_common_prefix(lower(v_peek_name), v_prefix_lower, v_delimiter);

        IF v_common_prefix IS NOT NULL THEN
            -- FOLDER: Handle offset, emit if needed, skip to next folder
            IF v_skipped < offsets THEN
                v_skipped := v_skipped + 1;
            ELSE
                name := substring(rtrim(storage.get_common_prefix(v_peek_name, v_prefix, v_delimiter), v_delimiter) from v_prefix_len + 1);
                id := NULL;
                updated_at := NULL;
                created_at := NULL;
                last_accessed_at := NULL;
                metadata := NULL;
                version := NULL;
                archived_at := NULL;
                is_delete_marker := NULL;
                is_versioned := NULL;
                RETURN NEXT;
                v_count := v_count + 1;
            END IF;

            -- Advance seek past the folder range
            IF v_is_asc THEN
                v_next_seek := lower(left(v_common_prefix, -1)) || chr(ascii(v_delimiter) + 1);
            ELSE
                v_next_seek := lower(v_common_prefix);
            END IF;
            v_next_seek_at := NULL;
            v_next_seek_version := '';
        ELSE
            -- FILE: Batch fetch using DYNAMIC SQL (overhead amortized over many rows)
            -- For ASC: upper_bound is the exclusive upper limit (< condition)
            -- For DESC: prefix_lower is the inclusive lower limit (>= condition)
            FOR v_current IN EXECUTE v_batch_query
                USING bucketname, v_next_seek,
                    CASE WHEN v_is_asc THEN COALESCE(v_upper_bound, v_prefix_lower) ELSE v_prefix_lower END, v_file_batch_size,
                    v_next_seek_at, v_next_seek_version
            LOOP
                v_common_prefix := storage.get_common_prefix(lower(v_current.name), v_prefix_lower, v_delimiter);

                IF v_common_prefix IS NOT NULL THEN
                    -- Hit a folder: exit batch, let peek handle it. Reset
                    -- strict mode too - it may have been set by an earlier
                    -- row in this same batch (see the single-row ASC advance
                    -- below), and v_next_seek here is the folder-triggering
                    -- row's own name, which the next peek must find inclusively.
                    v_next_seek := CASE
                        WHEN v_is_asc THEN lower(v_current.name)
                        ELSE lower(v_current.name) || v_delimiter
                    END;
                    v_next_seek_at := NULL;
                    v_next_seek_version := '';
                    v_next_seek_strict := false;
                    EXIT;
                END IF;

                -- Handle offset skipping
                IF v_skipped < offsets THEN
                    v_skipped := v_skipped + 1;
                ELSE
                    -- Emit file
                    name := substring(v_current.name from v_prefix_len + 1);
                    id := v_current.id;
                    updated_at := v_current.updated_at;
                    created_at := v_current.created_at;
                    last_accessed_at := v_current.last_accessed_at;
                    metadata := v_current.metadata;
                    version := v_current.version;
                    archived_at := v_current.archived_at;
                    is_delete_marker := v_current.is_delete_marker;
                    is_versioned := v_current.is_versioned;
                    RETURN NEXT;
                    v_count := v_count + 1;
                END IF;

                -- Multi-row mode must remain on this key until all of its
                -- versions have crossed the internal batch boundary.
                IF v_multi_row THEN
                    v_next_seek := lower(v_current.name);
                    v_next_seek_at := COALESCE(v_current.archived_at, 'infinity'::timestamptz);
                    v_next_seek_version := COALESCE(v_current.version, '');
                ELSIF v_is_asc THEN
                    -- Appending the delimiter as a fake lexical successor would
                    -- skip a real key like `name || '!'` (or any character
                    -- sorting below the delimiter), which sorts between `name`
                    -- and `name || delimiter`. Track the real name and mark the
                    -- next comparison strict instead - same fix as the
                    -- exhausted-key case above.
                    v_next_seek := lower(v_current.name);
                    v_next_seek_strict := true;
                ELSE
                    v_next_seek := lower(v_current.name);
                END IF;

                EXIT WHEN v_count >= v_limit;
            END LOOP;
        END IF;

        IF v_count = v_previous_count
           AND v_skipped = v_previous_skipped
           AND v_next_seek IS NOT DISTINCT FROM v_previous_seek
           AND v_next_seek_at IS NOT DISTINCT FROM v_previous_seek_at
           AND v_next_seek_version IS NOT DISTINCT FROM v_previous_seek_version THEN
            RAISE EXCEPTION 'storage.search made no progress at seek (%, %, %)',
                v_next_seek, v_next_seek_at, v_next_seek_version;
        END IF;
    END LOOP;
END;
$_$;


--
-- Name: search_by_timestamp(text, text, integer, integer, text, text, text, text, text, text, text); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.search_by_timestamp(p_prefix text, p_bucket_id text, p_limit integer, p_level integer, p_start_after text, p_sort_order text, p_sort_column text, p_sort_column_after text, noncurrent_versions text DEFAULT 'exclude'::text, delete_markers text DEFAULT 'exclude'::text, p_start_after_version text DEFAULT ''::text) RETURNS TABLE(key text, name text, id uuid, updated_at timestamp with time zone, created_at timestamp with time zone, last_accessed_at timestamp with time zone, metadata jsonb, version text, archived_at timestamp with time zone, is_delete_marker boolean, is_versioned boolean)
    LANGUAGE plpgsql STABLE
    AS $_$
DECLARE
    v_cursor_op text;
    v_query text;
    v_prefix text;
    v_prefix_pattern text;
    v_sort_order text;
    v_sort_column text;
    v_version_tiebreak text;
BEGIN
    v_prefix := coalesce(p_prefix, '');
    -- Keep the raw prefix for common-prefix calculations and escape only LIKE metacharacters.
    v_prefix_pattern := replace(v_prefix, chr(92), chr(92) || chr(92));
    v_prefix_pattern := replace(v_prefix_pattern, '%', chr(92) || '%');
    v_prefix_pattern := replace(v_prefix_pattern, '_', chr(92) || '_');

    -- COALESCE first: NULL NOT IN (...) evaluates to NULL (not TRUE), so a
    -- bare NOT IN check silently leaves an explicit NULL argument unreset.
    noncurrent_versions := COALESCE(noncurrent_versions, 'exclude');
    delete_markers := COALESCE(delete_markers, 'exclude');
    IF noncurrent_versions NOT IN ('exclude', 'only', 'include') THEN
        noncurrent_versions := 'exclude';
    END IF;
    IF delete_markers NOT IN ('exclude', 'only', 'include') THEN
        delete_markers := 'exclude';
    END IF;

    -- $9 is only populated in multi-row mode; it's always '' otherwise, so
    -- only use each row's real version as a tiebreak in multi-row mode.
    v_version_tiebreak := CASE WHEN noncurrent_versions IN ('only', 'include') THEN 'COALESCE(version, '''')' ELSE '''''' END;

    -- Defense-in-depth: this function is independently reachable and must
    -- not trust p_sort_order/p_sort_column to already be validated by a
    -- caller. Normalize to the same strict allow-list storage.search_v2
    -- uses before interpolating anything into dynamic SQL below.
    v_sort_order := lower(coalesce(p_sort_order, 'asc'));
    IF v_sort_order NOT IN ('asc', 'desc') THEN
        v_sort_order := 'asc';
    END IF;

    v_sort_column := lower(coalesce(p_sort_column, 'updated_at'));
    IF v_sort_column NOT IN ('updated_at', 'created_at') THEN
        v_sort_column := 'updated_at';
    END IF;

    IF v_sort_order = 'asc' THEN
        v_cursor_op := '>';
    ELSE
        v_cursor_op := '<';
    END IF;

    v_query := format($sql$
        WITH raw_objects AS (
            SELECT
                o.name AS obj_name,
                o.id AS obj_id,
                o.updated_at AS obj_updated_at,
                o.created_at AS obj_created_at,
                o.last_accessed_at AS obj_last_accessed_at,
                o.metadata AS obj_metadata,
                o.version AS obj_version,
                o.archived_at AS obj_archived_at,
                o.is_delete_marker AS obj_is_delete_marker,
                o.is_versioned AS obj_is_versioned,
                storage.get_common_prefix(o.name, $1, '/') AS common_prefix
            FROM storage.objects o
            WHERE o.bucket_id = $2
              AND o.name COLLATE "C" LIKE $10 || '%%'
              AND ($7 != 'exclude' OR o.archived_at IS NULL)
              AND ($7 != 'only' OR o.archived_at IS NOT NULL)
              AND ($8 != 'exclude' OR NOT o.is_delete_marker)
              AND ($8 != 'only' OR o.is_delete_marker)
        ),
        -- Aggregate common prefixes (folders)
        -- Both created_at and updated_at use MIN(obj_created_at) to match the old prefixes table behavior
        aggregated_prefixes AS (
            SELECT
                common_prefix AS name,
                NULL::uuid AS id,
                MIN(obj_created_at) AS updated_at,
                MIN(obj_created_at) AS created_at,
                NULL::timestamptz AS last_accessed_at,
                NULL::jsonb AS metadata,
                NULL::text AS version,
                NULL::timestamptz AS archived_at,
                NULL::boolean AS is_delete_marker,
                NULL::boolean AS is_versioned,
                TRUE AS is_prefix
            FROM raw_objects
            WHERE common_prefix IS NOT NULL
            GROUP BY common_prefix
        ),
        leaf_objects AS (
            SELECT
                obj_name AS name,
                obj_id AS id,
                obj_updated_at AS updated_at,
                obj_created_at AS created_at,
                obj_last_accessed_at AS last_accessed_at,
                obj_metadata AS metadata,
                obj_version AS version,
                obj_archived_at AS archived_at,
                obj_is_delete_marker AS is_delete_marker,
                obj_is_versioned AS is_versioned,
                FALSE AS is_prefix
            FROM raw_objects
            WHERE common_prefix IS NULL
        ),
        combined AS (
            SELECT * FROM aggregated_prefixes
            UNION ALL
            SELECT * FROM leaf_objects
        ),
        filtered AS (
            SELECT *
            FROM combined
            WHERE (
                $5 = ''
                OR ROW(
                    COALESCE(date_trunc('milliseconds', %I), 'epoch'::timestamptz),
                    name COLLATE "C",
                    %s
                ) %s ROW(
                    -- truncated the same way as the stored value above
                    date_trunc('milliseconds', COALESCE(NULLIF($6, '')::timestamptz, 'epoch'::timestamptz)),
                    $5,
                    $9
                )
            )
        )
        SELECT
            split_part(name, '/', $3) AS key,
            name,
            id,
            updated_at,
            created_at,
            last_accessed_at,
            metadata,
            version,
            archived_at,
            is_delete_marker,
            is_versioned
        FROM filtered
        ORDER BY
            COALESCE(date_trunc('milliseconds', %I), 'epoch'::timestamptz) %s,
            name COLLATE "C" %s,
            COALESCE(version, '') %s
        LIMIT $4
    $sql$,
        v_sort_column,
        v_version_tiebreak,
        v_cursor_op,
        v_sort_column,
        v_sort_order,
        v_sort_order,
        v_sort_order
    );

    -- version is the third tiebreak component for two versions of the same
    -- key tying on both timestamp and name (see filtered CTE / ORDER BY above)
    RETURN QUERY EXECUTE v_query
    USING v_prefix, p_bucket_id, p_level, p_limit, p_start_after, p_sort_column_after, noncurrent_versions, delete_markers, coalesce(p_start_after_version, ''), v_prefix_pattern;
END;
$_$;


--
-- Name: search_v2(text, text, integer, integer, text, text, text, text, text, text, timestamp with time zone, text, boolean); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.search_v2(prefix text, bucket_name text, limits integer DEFAULT 100, levels integer DEFAULT 1, start_after text DEFAULT ''::text, sort_order text DEFAULT 'asc'::text, sort_column text DEFAULT 'name'::text, sort_column_after text DEFAULT ''::text, noncurrent_versions text DEFAULT 'exclude'::text, delete_markers text DEFAULT 'exclude'::text, start_after_archived_at timestamp with time zone DEFAULT NULL::timestamp with time zone, start_after_version text DEFAULT ''::text, start_after_is_continuation boolean DEFAULT false) RETURNS TABLE(key text, name text, id uuid, updated_at timestamp with time zone, created_at timestamp with time zone, last_accessed_at timestamp with time zone, metadata jsonb, version text, archived_at timestamp with time zone, is_delete_marker boolean, is_versioned boolean)
    LANGUAGE plpgsql STABLE
    AS $$
DECLARE
    v_sort_col text;
    v_sort_ord text;
    v_limit int;
BEGIN
    -- Cap limit to maximum of 1500 records
    v_limit := LEAST(coalesce(limits, 100), 1500);

    -- Validate and normalize sort_order
    v_sort_ord := lower(coalesce(sort_order, 'asc'));
    IF v_sort_ord NOT IN ('asc', 'desc') THEN
        v_sort_ord := 'asc';
    END IF;

    -- Validate and normalize sort_column
    v_sort_col := lower(coalesce(sort_column, 'name'));
    IF v_sort_col NOT IN ('name', 'updated_at', 'created_at') THEN
        v_sort_col := 'name';
    END IF;

    -- Route to appropriate implementation
    IF v_sort_col = 'name' THEN
        -- Use list_objects_with_delimiter for name sorting (most efficient: O(k * log n))
        RETURN QUERY
        SELECT
            split_part(l.name, '/', levels) AS key,
            l.name AS name,
            l.id,
            l.updated_at,
            l.created_at,
            l.last_accessed_at,
            l.metadata,
            l.version,
            l.archived_at,
            l.is_delete_marker,
            l.is_versioned
        FROM storage.list_objects_with_delimiter(
            bucket_name,
            coalesce(prefix, ''),
            '/',
            v_limit,
            CASE WHEN start_after_is_continuation THEN '' ELSE start_after END,
            CASE WHEN start_after_is_continuation THEN start_after ELSE '' END,
            v_sort_ord,
            noncurrent_versions,
            delete_markers,
            start_after_archived_at,
            start_after_version
        ) l;
    ELSE
        -- Use aggregation approach for timestamp sorting
        -- Not efficient for large datasets but supports correct pagination
        RETURN QUERY SELECT * FROM storage.search_by_timestamp(
            prefix, bucket_name, v_limit, levels, start_after,
            v_sort_ord, v_sort_col, sort_column_after,
            noncurrent_versions, delete_markers, start_after_version
        );
    END IF;
END;
$$;


--
-- Name: update_updated_at_column(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.update_updated_at_column() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW; 
END;
$$;


--
-- Name: wake_lifecycle_state(); Type: FUNCTION; Schema: storage; Owner: -
--

CREATE FUNCTION storage.wake_lifecycle_state() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
BEGIN
    IF TG_OP = 'INSERT' AND NEW.lifecycle_configuration IS NULL THEN
        RETURN NEW;
    END IF;

    PERFORM storage.reconcile_lifecycle_state(NEW.id, false);
    RETURN NEW;
END;
$$;


--
-- Name: audit_log_entries; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.audit_log_entries (
    instance_id uuid,
    id uuid NOT NULL,
    payload json,
    created_at timestamp with time zone,
    ip_address character varying(64) DEFAULT ''::character varying NOT NULL
);


--
-- Name: TABLE audit_log_entries; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.audit_log_entries IS 'Auth: Audit trail for user actions.';


--
-- Name: custom_oauth_providers; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.custom_oauth_providers (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    provider_type text NOT NULL,
    identifier text NOT NULL,
    name text NOT NULL,
    client_id text NOT NULL,
    client_secret text NOT NULL,
    acceptable_client_ids text[] DEFAULT '{}'::text[] NOT NULL,
    scopes text[] DEFAULT '{}'::text[] NOT NULL,
    pkce_enabled boolean DEFAULT true NOT NULL,
    attribute_mapping jsonb DEFAULT '{}'::jsonb NOT NULL,
    authorization_params jsonb DEFAULT '{}'::jsonb NOT NULL,
    enabled boolean DEFAULT true NOT NULL,
    email_optional boolean DEFAULT false NOT NULL,
    issuer text,
    discovery_url text,
    skip_nonce_check boolean DEFAULT false NOT NULL,
    cached_discovery jsonb,
    discovery_cached_at timestamp with time zone,
    authorization_url text,
    token_url text,
    userinfo_url text,
    jwks_uri text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    custom_claims_allowlist text[] DEFAULT '{}'::text[] NOT NULL,
    client_auth_method text DEFAULT 'client_secret'::text NOT NULL,
    client_assertion_audience text,
    CONSTRAINT custom_oauth_providers_authorization_url_https CHECK (((authorization_url IS NULL) OR (authorization_url ~~ 'https://%'::text))),
    CONSTRAINT custom_oauth_providers_authorization_url_length CHECK (((authorization_url IS NULL) OR (char_length(authorization_url) <= 2048))),
    CONSTRAINT custom_oauth_providers_client_id_length CHECK (((char_length(client_id) >= 1) AND (char_length(client_id) <= 512))),
    CONSTRAINT custom_oauth_providers_discovery_url_length CHECK (((discovery_url IS NULL) OR (char_length(discovery_url) <= 2048))),
    CONSTRAINT custom_oauth_providers_identifier_format CHECK ((identifier ~ '^[a-z0-9][a-z0-9:-]{0,48}[a-z0-9]$'::text)),
    CONSTRAINT custom_oauth_providers_issuer_length CHECK (((issuer IS NULL) OR ((char_length(issuer) >= 1) AND (char_length(issuer) <= 2048)))),
    CONSTRAINT custom_oauth_providers_jwks_uri_https CHECK (((jwks_uri IS NULL) OR (jwks_uri ~~ 'https://%'::text))),
    CONSTRAINT custom_oauth_providers_jwks_uri_length CHECK (((jwks_uri IS NULL) OR (char_length(jwks_uri) <= 2048))),
    CONSTRAINT custom_oauth_providers_name_length CHECK (((char_length(name) >= 1) AND (char_length(name) <= 100))),
    CONSTRAINT custom_oauth_providers_oauth2_requires_endpoints CHECK (((provider_type <> 'oauth2'::text) OR ((authorization_url IS NOT NULL) AND (token_url IS NOT NULL) AND (userinfo_url IS NOT NULL)))),
    CONSTRAINT custom_oauth_providers_oidc_discovery_url_https CHECK (((provider_type <> 'oidc'::text) OR (discovery_url IS NULL) OR (discovery_url ~~ 'https://%'::text))),
    CONSTRAINT custom_oauth_providers_oidc_issuer_https CHECK (((provider_type <> 'oidc'::text) OR (issuer IS NULL) OR (issuer ~~ 'https://%'::text))),
    CONSTRAINT custom_oauth_providers_oidc_requires_issuer CHECK (((provider_type <> 'oidc'::text) OR (issuer IS NOT NULL))),
    CONSTRAINT custom_oauth_providers_provider_type_check CHECK ((provider_type = ANY (ARRAY['oauth2'::text, 'oidc'::text]))),
    CONSTRAINT custom_oauth_providers_token_url_https CHECK (((token_url IS NULL) OR (token_url ~~ 'https://%'::text))),
    CONSTRAINT custom_oauth_providers_token_url_length CHECK (((token_url IS NULL) OR (char_length(token_url) <= 2048))),
    CONSTRAINT custom_oauth_providers_userinfo_url_https CHECK (((userinfo_url IS NULL) OR (userinfo_url ~~ 'https://%'::text))),
    CONSTRAINT custom_oauth_providers_userinfo_url_length CHECK (((userinfo_url IS NULL) OR (char_length(userinfo_url) <= 2048)))
);


--
-- Name: flow_state; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.flow_state (
    id uuid NOT NULL,
    user_id uuid,
    auth_code text,
    code_challenge_method auth.code_challenge_method,
    code_challenge text,
    provider_type text NOT NULL,
    provider_access_token text,
    provider_refresh_token text,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    authentication_method text NOT NULL,
    auth_code_issued_at timestamp with time zone,
    invite_token text,
    referrer text,
    oauth_client_state_id uuid,
    linking_target_id uuid,
    email_optional boolean DEFAULT false NOT NULL
);


--
-- Name: TABLE flow_state; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.flow_state IS 'Stores metadata for all OAuth/SSO login flows';


--
-- Name: identities; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.identities (
    provider_id text NOT NULL,
    user_id uuid NOT NULL,
    identity_data jsonb NOT NULL,
    provider text NOT NULL,
    last_sign_in_at timestamp with time zone,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    email text GENERATED ALWAYS AS (lower((identity_data ->> 'email'::text))) STORED,
    id uuid DEFAULT gen_random_uuid() NOT NULL
);


--
-- Name: TABLE identities; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.identities IS 'Auth: Stores identities associated to a user.';


--
-- Name: COLUMN identities.email; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON COLUMN auth.identities.email IS 'Auth: Email is a generated column that references the optional email property in the identity_data';


--
-- Name: instances; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.instances (
    id uuid NOT NULL,
    uuid uuid,
    raw_base_config text,
    created_at timestamp with time zone,
    updated_at timestamp with time zone
);


--
-- Name: TABLE instances; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.instances IS 'Auth: Manages users across multiple sites.';


--
-- Name: mfa_amr_claims; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.mfa_amr_claims (
    session_id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    authentication_method text NOT NULL,
    id uuid NOT NULL
);


--
-- Name: TABLE mfa_amr_claims; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.mfa_amr_claims IS 'auth: stores authenticator method reference claims for multi factor authentication';


--
-- Name: mfa_challenges; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.mfa_challenges (
    id uuid NOT NULL,
    factor_id uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    verified_at timestamp with time zone,
    ip_address inet NOT NULL,
    otp_code text,
    web_authn_session_data jsonb
);


--
-- Name: TABLE mfa_challenges; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.mfa_challenges IS 'auth: stores metadata about challenge requests made';


--
-- Name: mfa_factors; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.mfa_factors (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    friendly_name text,
    factor_type auth.factor_type NOT NULL,
    status auth.factor_status NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    secret text,
    phone text,
    last_challenged_at timestamp with time zone,
    web_authn_credential jsonb,
    web_authn_aaguid uuid,
    last_webauthn_challenge_data jsonb
);


--
-- Name: TABLE mfa_factors; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.mfa_factors IS 'auth: stores metadata about factors';


--
-- Name: COLUMN mfa_factors.last_webauthn_challenge_data; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON COLUMN auth.mfa_factors.last_webauthn_challenge_data IS 'Stores the latest WebAuthn challenge data including attestation/assertion for customer verification';


--
-- Name: mfa_recovery_code_sets; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.mfa_recovery_code_sets (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    mfa_factor_id uuid NOT NULL,
    failed_verification_count integer DEFAULT 0 NOT NULL,
    verification_locked_until timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT mfa_recovery_code_sets_failed_verification_count_check CHECK ((failed_verification_count >= 0))
);


--
-- Name: mfa_recovery_codes; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.mfa_recovery_codes (
    id uuid NOT NULL,
    mfa_recovery_code_set_id uuid NOT NULL,
    code_hash text NOT NULL,
    consumed_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: oauth_authorizations; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.oauth_authorizations (
    id uuid NOT NULL,
    authorization_id text NOT NULL,
    client_id uuid NOT NULL,
    user_id uuid,
    redirect_uri text NOT NULL,
    scope text NOT NULL,
    state text,
    resource text,
    code_challenge text,
    code_challenge_method auth.code_challenge_method,
    response_type auth.oauth_response_type DEFAULT 'code'::auth.oauth_response_type NOT NULL,
    status auth.oauth_authorization_status DEFAULT 'pending'::auth.oauth_authorization_status NOT NULL,
    authorization_code text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone DEFAULT (now() + '00:03:00'::interval) NOT NULL,
    approved_at timestamp with time zone,
    nonce text,
    CONSTRAINT oauth_authorizations_authorization_code_length CHECK ((char_length(authorization_code) <= 255)),
    CONSTRAINT oauth_authorizations_code_challenge_length CHECK ((char_length(code_challenge) <= 128)),
    CONSTRAINT oauth_authorizations_expires_at_future CHECK ((expires_at > created_at)),
    CONSTRAINT oauth_authorizations_nonce_length CHECK ((char_length(nonce) <= 255)),
    CONSTRAINT oauth_authorizations_redirect_uri_length CHECK ((char_length(redirect_uri) <= 2048)),
    CONSTRAINT oauth_authorizations_resource_length CHECK ((char_length(resource) <= 2048)),
    CONSTRAINT oauth_authorizations_scope_length CHECK ((char_length(scope) <= 4096)),
    CONSTRAINT oauth_authorizations_state_length CHECK ((char_length(state) <= 4096))
);


--
-- Name: oauth_client_states; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.oauth_client_states (
    id uuid NOT NULL,
    provider_type text NOT NULL,
    code_verifier text,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: TABLE oauth_client_states; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.oauth_client_states IS 'Stores OAuth states for third-party provider authentication flows where Supabase acts as the OAuth client.';


--
-- Name: oauth_clients; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.oauth_clients (
    id uuid NOT NULL,
    client_secret_hash text,
    registration_type auth.oauth_registration_type NOT NULL,
    redirect_uris text NOT NULL,
    grant_types text NOT NULL,
    client_name text,
    client_uri text,
    logo_uri text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    deleted_at timestamp with time zone,
    client_type auth.oauth_client_type DEFAULT 'confidential'::auth.oauth_client_type NOT NULL,
    token_endpoint_auth_method text NOT NULL,
    CONSTRAINT oauth_clients_client_name_length CHECK ((char_length(client_name) <= 1024)),
    CONSTRAINT oauth_clients_client_uri_length CHECK ((char_length(client_uri) <= 2048)),
    CONSTRAINT oauth_clients_logo_uri_length CHECK ((char_length(logo_uri) <= 2048)),
    CONSTRAINT oauth_clients_token_endpoint_auth_method_check CHECK ((token_endpoint_auth_method = ANY (ARRAY['client_secret_basic'::text, 'client_secret_post'::text, 'none'::text])))
);


--
-- Name: oauth_consents; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.oauth_consents (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    client_id uuid NOT NULL,
    scopes text NOT NULL,
    granted_at timestamp with time zone DEFAULT now() NOT NULL,
    revoked_at timestamp with time zone,
    CONSTRAINT oauth_consents_revoked_after_granted CHECK (((revoked_at IS NULL) OR (revoked_at >= granted_at))),
    CONSTRAINT oauth_consents_scopes_length CHECK ((char_length(scopes) <= 2048)),
    CONSTRAINT oauth_consents_scopes_not_empty CHECK ((char_length(TRIM(BOTH FROM scopes)) > 0))
);


--
-- Name: one_time_tokens; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.one_time_tokens (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    token_type auth.one_time_token_type NOT NULL,
    token_hash text NOT NULL,
    relates_to text NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone,
    link_token_hash text,
    CONSTRAINT one_time_tokens_token_hash_check CHECK ((char_length(token_hash) > 0))
);


--
-- Name: refresh_tokens; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.refresh_tokens (
    instance_id uuid,
    id bigint NOT NULL,
    token character varying(255),
    user_id character varying(255),
    revoked boolean,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    parent character varying(255),
    session_id uuid
);


--
-- Name: TABLE refresh_tokens; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.refresh_tokens IS 'Auth: Store of tokens used to refresh JWT tokens once they expire.';


--
-- Name: refresh_tokens_id_seq; Type: SEQUENCE; Schema: auth; Owner: -
--

CREATE SEQUENCE auth.refresh_tokens_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: refresh_tokens_id_seq; Type: SEQUENCE OWNED BY; Schema: auth; Owner: -
--

ALTER SEQUENCE auth.refresh_tokens_id_seq OWNED BY auth.refresh_tokens.id;


--
-- Name: saml_providers; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.saml_providers (
    id uuid NOT NULL,
    sso_provider_id uuid NOT NULL,
    entity_id text NOT NULL,
    metadata_xml text NOT NULL,
    metadata_url text,
    attribute_mapping jsonb,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    name_id_format text,
    dedicated_scope boolean,
    CONSTRAINT "entity_id not empty" CHECK ((char_length(entity_id) > 0)),
    CONSTRAINT "metadata_url not empty" CHECK (((metadata_url = NULL::text) OR (char_length(metadata_url) > 0))),
    CONSTRAINT "metadata_xml not empty" CHECK ((char_length(metadata_xml) > 0))
);


--
-- Name: TABLE saml_providers; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.saml_providers IS 'Auth: Manages SAML Identity Provider connections.';


--
-- Name: saml_relay_states; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.saml_relay_states (
    id uuid NOT NULL,
    sso_provider_id uuid NOT NULL,
    request_id text NOT NULL,
    for_email text,
    redirect_to text,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    flow_state_id uuid,
    CONSTRAINT "request_id not empty" CHECK ((char_length(request_id) > 0))
);


--
-- Name: TABLE saml_relay_states; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.saml_relay_states IS 'Auth: Contains SAML Relay State information for each Service Provider initiated login.';


--
-- Name: schema_migrations; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.schema_migrations (
    version character varying(255) NOT NULL
);


--
-- Name: TABLE schema_migrations; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.schema_migrations IS 'Auth: Manages updates to the auth system.';


--
-- Name: scim_tokens; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.scim_tokens (
    id uuid NOT NULL,
    sso_provider_id uuid NOT NULL,
    token_hash text NOT NULL,
    prefix text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone,
    revoked_at timestamp with time zone,
    last_used_at timestamp with time zone,
    CONSTRAINT scim_tokens_expires_at_future CHECK (((expires_at IS NULL) OR (expires_at > created_at))),
    CONSTRAINT scim_tokens_revoked_after_created CHECK (((revoked_at IS NULL) OR (revoked_at >= created_at))),
    CONSTRAINT scim_tokens_token_hash_check CHECK ((token_hash ~ '^[0-9a-f]{64}$'::text))
);


--
-- Name: scim_users; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.scim_users (
    id uuid NOT NULL,
    sso_provider_id uuid NOT NULL,
    user_id uuid,
    resource jsonb NOT NULL,
    user_name text GENERATED ALWAYS AS (lower((resource ->> 'userName'::text))) STORED NOT NULL,
    external_id text GENERATED ALWAYS AS ((resource ->> 'externalId'::text)) STORED,
    active boolean GENERATED ALWAYS AS (COALESCE(((resource ->> 'active'::text))::boolean, true)) STORED NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    deleted_at timestamp with time zone
);


--
-- Name: sessions; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.sessions (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    factor_id uuid,
    aal auth.aal_level,
    not_after timestamp with time zone,
    refreshed_at timestamp without time zone,
    user_agent text,
    ip inet,
    tag text,
    oauth_client_id uuid,
    refresh_token_hmac_key text,
    refresh_token_counter bigint,
    scopes text,
    CONSTRAINT sessions_scopes_length CHECK ((char_length(scopes) <= 4096))
);


--
-- Name: TABLE sessions; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.sessions IS 'Auth: Stores session data associated to a user.';


--
-- Name: COLUMN sessions.not_after; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON COLUMN auth.sessions.not_after IS 'Auth: Not after is a nullable column that contains a timestamp after which the session should be regarded as expired.';


--
-- Name: COLUMN sessions.refresh_token_hmac_key; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON COLUMN auth.sessions.refresh_token_hmac_key IS 'Holds a HMAC-SHA256 key used to sign refresh tokens for this session.';


--
-- Name: COLUMN sessions.refresh_token_counter; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON COLUMN auth.sessions.refresh_token_counter IS 'Holds the ID (counter) of the last issued refresh token.';


--
-- Name: sso_domains; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.sso_domains (
    id uuid NOT NULL,
    sso_provider_id uuid NOT NULL,
    domain text NOT NULL,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    CONSTRAINT "domain not empty" CHECK ((char_length(domain) > 0))
);


--
-- Name: TABLE sso_domains; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.sso_domains IS 'Auth: Manages SSO email address domain mapping to an SSO Identity Provider.';


--
-- Name: sso_providers; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.sso_providers (
    id uuid NOT NULL,
    resource_id text,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    disabled boolean,
    CONSTRAINT "resource_id not empty" CHECK (((resource_id = NULL::text) OR (char_length(resource_id) > 0)))
);


--
-- Name: TABLE sso_providers; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.sso_providers IS 'Auth: Manages SSO identity provider information; see saml_providers for SAML.';


--
-- Name: COLUMN sso_providers.resource_id; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON COLUMN auth.sso_providers.resource_id IS 'Auth: Uniquely identifies a SSO provider according to a user-chosen resource ID (case insensitive), useful in infrastructure as code.';


--
-- Name: users; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.users (
    instance_id uuid,
    id uuid NOT NULL,
    aud character varying(255),
    role character varying(255),
    email character varying(255),
    encrypted_password character varying(255),
    email_confirmed_at timestamp with time zone,
    invited_at timestamp with time zone,
    confirmation_token character varying(255),
    confirmation_sent_at timestamp with time zone,
    recovery_token character varying(255),
    recovery_sent_at timestamp with time zone,
    email_change_token_new character varying(255),
    email_change character varying(255),
    email_change_sent_at timestamp with time zone,
    last_sign_in_at timestamp with time zone,
    raw_app_meta_data jsonb,
    raw_user_meta_data jsonb,
    is_super_admin boolean,
    created_at timestamp with time zone,
    updated_at timestamp with time zone,
    phone text DEFAULT NULL::character varying,
    phone_confirmed_at timestamp with time zone,
    phone_change text DEFAULT ''::character varying,
    phone_change_token character varying(255) DEFAULT ''::character varying,
    phone_change_sent_at timestamp with time zone,
    confirmed_at timestamp with time zone GENERATED ALWAYS AS (LEAST(email_confirmed_at, phone_confirmed_at)) STORED,
    email_change_token_current character varying(255) DEFAULT ''::character varying,
    email_change_confirm_status smallint DEFAULT 0,
    banned_until timestamp with time zone,
    reauthentication_token character varying(255) DEFAULT ''::character varying,
    reauthentication_sent_at timestamp with time zone,
    is_sso_user boolean DEFAULT false NOT NULL,
    deleted_at timestamp with time zone,
    is_anonymous boolean DEFAULT false NOT NULL,
    CONSTRAINT users_email_change_confirm_status_check CHECK (((email_change_confirm_status >= 0) AND (email_change_confirm_status <= 2)))
);


--
-- Name: TABLE users; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON TABLE auth.users IS 'Auth: Stores user login data within a secure schema.';


--
-- Name: COLUMN users.is_sso_user; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON COLUMN auth.users.is_sso_user IS 'Auth: Set this column to true when the account comes from SSO. These accounts can have duplicate emails.';


--
-- Name: webauthn_challenges; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.webauthn_challenges (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid,
    challenge_type text NOT NULL,
    session_data jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    CONSTRAINT webauthn_challenges_challenge_type_check CHECK ((challenge_type = ANY (ARRAY['signup'::text, 'registration'::text, 'authentication'::text])))
);


--
-- Name: webauthn_credentials; Type: TABLE; Schema: auth; Owner: -
--

CREATE TABLE auth.webauthn_credentials (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid NOT NULL,
    credential_id bytea NOT NULL,
    public_key bytea NOT NULL,
    attestation_type text DEFAULT ''::text NOT NULL,
    aaguid uuid,
    sign_count bigint DEFAULT 0 NOT NULL,
    transports jsonb DEFAULT '[]'::jsonb NOT NULL,
    backup_eligible boolean DEFAULT false NOT NULL,
    backed_up boolean DEFAULT false NOT NULL,
    friendly_name text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    last_used_at timestamp with time zone
);


--
-- Name: balance_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.balance_history (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid NOT NULL,
    account_id uuid NOT NULL,
    old_balance numeric(24,8) NOT NULL,
    new_balance numeric(24,8) NOT NULL,
    changed_by uuid,
    reason text NOT NULL,
    order_id uuid,
    request_id uuid,
    changed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT balance_history_check CHECK ((old_balance <> new_balance))
);


--
-- Name: instruments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.instruments (
    symbol text NOT NULL,
    display_name text NOT NULL,
    kind text NOT NULL,
    min_size numeric(12,4) DEFAULT 0.01 NOT NULL,
    max_size numeric(12,4) DEFAULT 1.00 NOT NULL,
    step_size numeric(12,4) DEFAULT 0.01 NOT NULL,
    price_precision smallint NOT NULL,
    contract_size numeric(20,4) NOT NULL,
    enabled boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT instruments_check CHECK (((min_size > (0)::numeric) AND (max_size >= min_size) AND (step_size > (0)::numeric) AND (contract_size > (0)::numeric))),
    CONSTRAINT instruments_kind_check CHECK ((kind = ANY (ARRAY['crypto'::text, 'metal'::text, 'oil'::text, 'index'::text]))),
    CONSTRAINT instruments_price_precision_check CHECK (((price_precision >= 0) AND (price_precision <= 10)))
);


--
-- Name: liquidation_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.liquidation_events (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    request_id uuid NOT NULL,
    user_id uuid NOT NULL,
    account_id uuid NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    reason text DEFAULT 'equity_below_zero'::text NOT NULL,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    result jsonb DEFAULT '{}'::jsonb NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    max_attempts integer DEFAULT 10 NOT NULL,
    worker_id text,
    locked_at timestamp with time zone,
    lease_expires_at timestamp with time zone,
    last_attempt_at timestamp with time zone,
    next_attempt_at timestamp with time zone DEFAULT now() NOT NULL,
    last_error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    CONSTRAINT liquidation_events_attempts_check CHECK ((attempts >= 0)),
    CONSTRAINT liquidation_events_check CHECK (((status <> 'processing'::text) OR ((worker_id IS NOT NULL) AND (locked_at IS NOT NULL) AND (lease_expires_at IS NOT NULL)))),
    CONSTRAINT liquidation_events_check1 CHECK ((((status = 'completed'::text) AND (completed_at IS NOT NULL)) OR ((status <> 'completed'::text) AND (completed_at IS NULL)))),
    CONSTRAINT liquidation_events_max_attempts_check CHECK ((max_attempts > 0)),
    CONSTRAINT liquidation_events_payload_check CHECK ((jsonb_typeof(payload) = 'object'::text)),
    CONSTRAINT liquidation_events_result_check CHECK ((jsonb_typeof(result) = 'object'::text)),
    CONSTRAINT liquidation_events_status_check CHECK ((status = 'completed'::text))
);


--
-- Name: TABLE liquidation_events; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.liquidation_events IS 'Completed account-level Engine liquidation synchronization receipts only. Liquidation is computed and executed atomically in the Python Engine, then persisted here.';


--
-- Name: order_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.order_events (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    request_id uuid NOT NULL,
    user_id uuid NOT NULL,
    order_id uuid,
    event_type text NOT NULL,
    payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    max_attempts integer DEFAULT 10 NOT NULL,
    worker_id text,
    locked_at timestamp with time zone,
    lease_expires_at timestamp with time zone,
    last_attempt_at timestamp with time zone,
    next_attempt_at timestamp with time zone DEFAULT now() NOT NULL,
    last_error text,
    result jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    CONSTRAINT order_events_attempts_check CHECK ((attempts >= 0)),
    CONSTRAINT order_events_check CHECK (((status <> 'processing'::text) OR ((worker_id IS NOT NULL) AND (locked_at IS NOT NULL) AND (lease_expires_at IS NOT NULL)))),
    CONSTRAINT order_events_check1 CHECK ((((status = 'completed'::text) AND (completed_at IS NOT NULL)) OR ((status <> 'completed'::text) AND (completed_at IS NULL)))),
    CONSTRAINT order_events_check2 CHECK (((event_type <> ALL (ARRAY['modify_order'::text, 'cancel_order'::text, 'close_order'::text])) OR (order_id IS NOT NULL))),
    CONSTRAINT order_events_event_type_check CHECK ((event_type = ANY (ARRAY['place_order'::text, 'modify_order'::text, 'cancel_order'::text, 'close_order'::text, 'pending_fill'::text, 'reject_pending_order'::text]))),
    CONSTRAINT order_events_max_attempts_check CHECK ((max_attempts > 0)),
    CONSTRAINT order_events_payload_check CHECK ((jsonb_typeof(payload) = 'object'::text)),
    CONSTRAINT order_events_result_check CHECK ((jsonb_typeof(result) = 'object'::text)),
    CONSTRAINT order_events_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'completed'::text, 'rejected'::text])))
);


--
-- Name: TABLE order_events; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.order_events IS 'Completed Engine-to-Supabase order synchronization receipts only. This table cannot be used as an order-intake or processing queue. Orders enter only through Cloudflare Order Worker to Python Engine.';


--
-- Name: orders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.orders (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    account_id uuid NOT NULL,
    user_id uuid NOT NULL,
    symbol text NOT NULL,
    side text NOT NULL,
    order_type text NOT NULL,
    size numeric(12,4) NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    pending_price numeric(24,8),
    entry_price numeric(24,8),
    exit_price numeric(24,8),
    take_profit numeric(24,8),
    stop_loss numeric(24,8),
    leverage integer DEFAULT 300 NOT NULL,
    margin numeric(24,8) DEFAULT 0 NOT NULL,
    commission numeric(24,8) DEFAULT 0 NOT NULL,
    pnl numeric(24,8) DEFAULT 0 NOT NULL,
    close_reason text,
    cancel_reason text,
    reject_reason text,
    client_request_id text,
    version bigint DEFAULT 1 NOT NULL,
    liquidation_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    filled_at timestamp with time zone,
    closed_at timestamp with time zone,
    execution_request_id uuid,
    CONSTRAINT orders_check CHECK ((((pending_price IS NULL) OR (pending_price > (0)::numeric)) AND ((entry_price IS NULL) OR (entry_price > (0)::numeric)) AND ((exit_price IS NULL) OR (exit_price > (0)::numeric)) AND ((take_profit IS NULL) OR (take_profit > (0)::numeric)) AND ((stop_loss IS NULL) OR (stop_loss > (0)::numeric)))),
    CONSTRAINT orders_close_reason_check CHECK (((close_reason IS NULL) OR (close_reason = ANY (ARRAY['manual'::text, 'take_profit'::text, 'stop_loss'::text, 'liquidation'::text])))),
    CONSTRAINT orders_commission_check CHECK ((commission >= (0)::numeric)),
    CONSTRAINT orders_leverage_check CHECK ((leverage > 0)),
    CONSTRAINT orders_margin_check CHECK ((margin >= (0)::numeric)),
    CONSTRAINT orders_order_type_check CHECK ((order_type = ANY (ARRAY['market'::text, 'limit'::text, 'stop'::text]))),
    CONSTRAINT orders_side_check CHECK ((side = ANY (ARRAY['buy'::text, 'sell'::text]))),
    CONSTRAINT orders_size_check CHECK ((size > (0)::numeric)),
    CONSTRAINT orders_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'open'::text, 'closed'::text, 'cancelled'::text, 'rejected'::text]))),
    CONSTRAINT orders_version_check CHECK ((version > 0))
);


--
-- Name: profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.profiles (
    id uuid NOT NULL,
    full_name text,
    role text DEFAULT 'user'::text NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    email text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT profiles_role_check CHECK ((role = ANY (ARRAY['user'::text, 'deputy'::text, 'admin'::text])))
);


--
-- Name: trading_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.trading_accounts (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid NOT NULL,
    balance numeric(24,8) DEFAULT 0 NOT NULL,
    equity numeric(24,8) DEFAULT 0 NOT NULL,
    floating_pnl numeric(24,8) DEFAULT 0 NOT NULL,
    used_margin numeric(24,8) DEFAULT 0 NOT NULL,
    free_margin numeric(24,8) DEFAULT 0 NOT NULL,
    pending_margin numeric(24,8) DEFAULT 0 NOT NULL,
    margin_level numeric(24,8),
    leverage integer DEFAULT 300 NOT NULL,
    account_version bigint DEFAULT 1 NOT NULL,
    liquidation_status text DEFAULT 'active'::text NOT NULL,
    liquidated_at timestamp with time zone,
    liquidation_id uuid,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT trading_accounts_account_version_check CHECK ((account_version > 0)),
    CONSTRAINT trading_accounts_check CHECK (((used_margin >= (0)::numeric) AND (pending_margin >= (0)::numeric))),
    CONSTRAINT trading_accounts_leverage_check CHECK ((leverage > 0)),
    CONSTRAINT trading_accounts_liquidation_status_check CHECK ((liquidation_status = ANY (ARRAY['active'::text, 'liquidating'::text, 'liquidated'::text])))
);


--
-- Name: transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transactions (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid NOT NULL,
    user_email text NOT NULL,
    type text NOT NULL,
    amount numeric(24,8) NOT NULL,
    balance_at_request numeric(24,8) NOT NULL,
    currency text DEFAULT 'USDT'::text NOT NULL,
    network text NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    description text,
    destination_address text,
    transaction_hash text,
    deposit_wallet_address text,
    admin_note text,
    reviewed_by uuid,
    reviewed_at timestamp with time zone,
    balance_request_id uuid,
    applied_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    wallet_id uuid,
    refunded_at timestamp with time zone,
    CONSTRAINT transactions_amount_check CHECK ((amount > (0)::numeric)),
    CONSTRAINT transactions_currency_check CHECK ((currency = 'USDT'::text)),
    CONSTRAINT transactions_network_check CHECK ((network = ANY (ARRAY['TRC20'::text, 'BEP20'::text]))),
    CONSTRAINT transactions_review_consistency CHECK ((((type = 'deposit'::text) AND (((status = 'pending'::text) AND (reviewed_by IS NULL) AND (reviewed_at IS NULL) AND (applied_at IS NULL) AND (refunded_at IS NULL)) OR ((status = 'rejected'::text) AND (reviewed_by IS NOT NULL) AND (reviewed_at IS NOT NULL) AND (applied_at IS NULL) AND (refunded_at IS NULL)) OR ((status = 'completed'::text) AND (reviewed_by IS NOT NULL) AND (reviewed_at IS NOT NULL) AND (applied_at IS NOT NULL) AND (refunded_at IS NULL)))) OR ((type = 'withdraw'::text) AND (((status = 'pending'::text) AND (reviewed_by IS NULL) AND (reviewed_at IS NULL) AND (refunded_at IS NULL)) OR ((status = 'completed'::text) AND (reviewed_by IS NOT NULL) AND (reviewed_at IS NOT NULL) AND (applied_at IS NOT NULL) AND (refunded_at IS NULL)) OR ((status = 'rejected'::text) AND (((reviewed_by IS NULL) AND (reviewed_at IS NULL) AND (applied_at IS NULL) AND (refunded_at IS NULL)) OR ((reviewed_by IS NOT NULL) AND (reviewed_at IS NOT NULL) AND (applied_at IS NOT NULL) AND (refunded_at IS NOT NULL)))))))),
    CONSTRAINT transactions_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'completed'::text, 'rejected'::text]))),
    CONSTRAINT transactions_type_check CHECK ((type = ANY (ARRAY['deposit'::text, 'withdraw'::text])))
);


--
-- Name: wallets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.wallets (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name text NOT NULL,
    currency text DEFAULT 'USDT'::text NOT NULL,
    network text NOT NULL,
    wallet_address text NOT NULL,
    image_url text,
    is_active boolean DEFAULT true NOT NULL,
    display_order integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT wallets_currency_check CHECK ((currency = 'USDT'::text)),
    CONSTRAINT wallets_display_order_check CHECK ((display_order >= 0)),
    CONSTRAINT wallets_name_check CHECK ((length(TRIM(BOTH FROM name)) > 0)),
    CONSTRAINT wallets_network_check CHECK ((network = ANY (ARRAY['TRC20'::text, 'BEP20'::text]))),
    CONSTRAINT wallets_wallet_address_check CHECK ((length(TRIM(BOTH FROM wallet_address)) > 0))
);


--
-- Name: bucket_lifecycle_states; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.bucket_lifecycle_states (
    bucket_id text NOT NULL,
    generation uuid,
    next_run_at timestamp with time zone,
    claim_id uuid,
    claim_until timestamp with time zone,
    continuation jsonb,
    last_started_at timestamp with time zone,
    last_completed_at timestamp with time zone,
    last_success_at timestamp with time zone,
    last_result jsonb,
    failure_count integer DEFAULT 0 NOT NULL,
    last_error jsonb,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT bucket_lifecycle_continuation_object_check CHECK (((continuation IS NULL) OR (jsonb_typeof(continuation) = 'object'::text))),
    CONSTRAINT bucket_lifecycle_failure_count_check CHECK ((failure_count >= 0)),
    CONSTRAINT bucket_lifecycle_last_result_object_check CHECK (((last_result IS NULL) OR (jsonb_typeof(last_result) = 'object'::text))),
    CONSTRAINT bucket_lifecycle_recovery_due_check CHECK (((next_run_at IS NOT NULL) OR (NOT jsonb_path_exists(COALESCE(continuation, '{}'::jsonb), '$."batch"."inFlight"'::jsonpath))))
);


--
-- Name: buckets; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.buckets (
    id text NOT NULL,
    name text NOT NULL,
    owner uuid,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now(),
    public boolean DEFAULT false,
    avif_autodetection boolean DEFAULT false,
    file_size_limit bigint,
    allowed_mime_types text[],
    owner_id text,
    type storage.buckettype DEFAULT 'STANDARD'::storage.buckettype NOT NULL,
    versioning_status text DEFAULT 'DISABLED'::text NOT NULL,
    lifecycle_configuration jsonb,
    lifecycle_configuration_generation uuid,
    CONSTRAINT buckets_lifecycle_configuration_pair_check CHECK (((lifecycle_configuration IS NULL) = (lifecycle_configuration_generation IS NULL))),
    CONSTRAINT buckets_lifecycle_configuration_shape_check CHECK (((lifecycle_configuration IS NULL) OR ((jsonb_typeof(lifecycle_configuration) = 'object'::text) AND (lifecycle_configuration ? 'rules'::text) AND
CASE
    WHEN (jsonb_typeof((lifecycle_configuration -> 'rules'::text)) = 'array'::text) THEN ((jsonb_array_length((lifecycle_configuration -> 'rules'::text)) >= 1) AND (jsonb_array_length((lifecycle_configuration -> 'rules'::text)) <= 1000))
    ELSE false
END))),
    CONSTRAINT buckets_lifecycle_configuration_standard_only_check CHECK (((type = 'STANDARD'::storage.buckettype) OR ((lifecycle_configuration IS NULL) AND (lifecycle_configuration_generation IS NULL)))),
    CONSTRAINT buckets_versioning_standard_only_check CHECK (((type = 'STANDARD'::storage.buckettype) OR (versioning_status = 'DISABLED'::text))),
    CONSTRAINT buckets_versioning_status_check CHECK ((versioning_status = ANY (ARRAY['DISABLED'::text, 'ENABLED'::text, 'SUSPENDED'::text])))
);


--
-- Name: COLUMN buckets.owner; Type: COMMENT; Schema: storage; Owner: -
--

COMMENT ON COLUMN storage.buckets.owner IS 'Field is deprecated, use owner_id instead';


--
-- Name: buckets_analytics; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.buckets_analytics (
    name text NOT NULL,
    type storage.buckettype DEFAULT 'ANALYTICS'::storage.buckettype NOT NULL,
    format text DEFAULT 'ICEBERG'::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    deleted_at timestamp with time zone
);


--
-- Name: buckets_vectors; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.buckets_vectors (
    id text NOT NULL,
    type storage.buckettype DEFAULT 'VECTOR'::storage.buckettype NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: lifecycle_abandoned_artifacts; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.lifecycle_abandoned_artifacts (
    bucket_id text NOT NULL,
    key text NOT NULL,
    name text NOT NULL,
    version text,
    attempted_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: migrations; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.migrations (
    id integer NOT NULL,
    name character varying(100) NOT NULL,
    hash character varying(40) NOT NULL,
    executed_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP
);


--
-- Name: objects; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.objects (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    bucket_id text,
    name text,
    owner uuid,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now(),
    last_accessed_at timestamp with time zone DEFAULT now(),
    metadata jsonb,
    path_tokens text[] GENERATED ALWAYS AS (string_to_array(name, '/'::text)) STORED,
    version text,
    owner_id text,
    user_metadata jsonb,
    archived_at timestamp with time zone,
    is_delete_marker boolean DEFAULT false NOT NULL,
    is_versioned boolean DEFAULT false NOT NULL
);


--
-- Name: COLUMN objects.owner; Type: COMMENT; Schema: storage; Owner: -
--

COMMENT ON COLUMN storage.objects.owner IS 'Field is deprecated, use owner_id instead';


--
-- Name: s3_multipart_uploads; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.s3_multipart_uploads (
    id text NOT NULL,
    in_progress_size bigint DEFAULT 0 NOT NULL,
    upload_signature text NOT NULL,
    bucket_id text NOT NULL,
    key text NOT NULL COLLATE pg_catalog."C",
    version text NOT NULL,
    owner_id text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    user_metadata jsonb,
    metadata jsonb
);


--
-- Name: s3_multipart_uploads_parts; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.s3_multipart_uploads_parts (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    upload_id text NOT NULL,
    size bigint DEFAULT 0 NOT NULL,
    part_number integer NOT NULL,
    bucket_id text NOT NULL,
    key text NOT NULL COLLATE pg_catalog."C",
    etag text NOT NULL,
    owner_id text,
    version text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: vector_indexes; Type: TABLE; Schema: storage; Owner: -
--

CREATE TABLE storage.vector_indexes (
    id text DEFAULT gen_random_uuid() NOT NULL,
    name text NOT NULL COLLATE pg_catalog."C",
    bucket_id text NOT NULL,
    data_type text NOT NULL,
    dimension integer NOT NULL,
    distance_metric text NOT NULL,
    metadata_configuration jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: refresh_tokens id; Type: DEFAULT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.refresh_tokens ALTER COLUMN id SET DEFAULT nextval('auth.refresh_tokens_id_seq'::regclass);


--
-- Name: mfa_amr_claims amr_id_pk; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_amr_claims
    ADD CONSTRAINT amr_id_pk PRIMARY KEY (id);


--
-- Name: audit_log_entries audit_log_entries_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.audit_log_entries
    ADD CONSTRAINT audit_log_entries_pkey PRIMARY KEY (id);


--
-- Name: custom_oauth_providers custom_oauth_providers_identifier_key; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.custom_oauth_providers
    ADD CONSTRAINT custom_oauth_providers_identifier_key UNIQUE (identifier);


--
-- Name: custom_oauth_providers custom_oauth_providers_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.custom_oauth_providers
    ADD CONSTRAINT custom_oauth_providers_pkey PRIMARY KEY (id);


--
-- Name: flow_state flow_state_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.flow_state
    ADD CONSTRAINT flow_state_pkey PRIMARY KEY (id);


--
-- Name: identities identities_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.identities
    ADD CONSTRAINT identities_pkey PRIMARY KEY (id);


--
-- Name: identities identities_provider_id_provider_unique; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.identities
    ADD CONSTRAINT identities_provider_id_provider_unique UNIQUE (provider_id, provider);


--
-- Name: instances instances_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.instances
    ADD CONSTRAINT instances_pkey PRIMARY KEY (id);


--
-- Name: mfa_amr_claims mfa_amr_claims_session_id_authentication_method_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_amr_claims
    ADD CONSTRAINT mfa_amr_claims_session_id_authentication_method_pkey UNIQUE (session_id, authentication_method);


--
-- Name: mfa_challenges mfa_challenges_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_challenges
    ADD CONSTRAINT mfa_challenges_pkey PRIMARY KEY (id);


--
-- Name: mfa_factors mfa_factors_last_challenged_at_key; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_factors
    ADD CONSTRAINT mfa_factors_last_challenged_at_key UNIQUE (last_challenged_at);


--
-- Name: mfa_factors mfa_factors_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_factors
    ADD CONSTRAINT mfa_factors_pkey PRIMARY KEY (id);


--
-- Name: mfa_recovery_code_sets mfa_recovery_code_sets_mfa_factor_id_key; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_recovery_code_sets
    ADD CONSTRAINT mfa_recovery_code_sets_mfa_factor_id_key UNIQUE (mfa_factor_id);


--
-- Name: mfa_recovery_code_sets mfa_recovery_code_sets_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_recovery_code_sets
    ADD CONSTRAINT mfa_recovery_code_sets_pkey PRIMARY KEY (id);


--
-- Name: mfa_recovery_code_sets mfa_recovery_code_sets_user_id_key; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_recovery_code_sets
    ADD CONSTRAINT mfa_recovery_code_sets_user_id_key UNIQUE (user_id);


--
-- Name: mfa_recovery_codes mfa_recovery_codes_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_recovery_codes
    ADD CONSTRAINT mfa_recovery_codes_pkey PRIMARY KEY (id);


--
-- Name: oauth_authorizations oauth_authorizations_authorization_code_key; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_authorizations
    ADD CONSTRAINT oauth_authorizations_authorization_code_key UNIQUE (authorization_code);


--
-- Name: oauth_authorizations oauth_authorizations_authorization_id_key; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_authorizations
    ADD CONSTRAINT oauth_authorizations_authorization_id_key UNIQUE (authorization_id);


--
-- Name: oauth_authorizations oauth_authorizations_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_authorizations
    ADD CONSTRAINT oauth_authorizations_pkey PRIMARY KEY (id);


--
-- Name: oauth_client_states oauth_client_states_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_client_states
    ADD CONSTRAINT oauth_client_states_pkey PRIMARY KEY (id);


--
-- Name: oauth_clients oauth_clients_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_clients
    ADD CONSTRAINT oauth_clients_pkey PRIMARY KEY (id);


--
-- Name: oauth_consents oauth_consents_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_consents
    ADD CONSTRAINT oauth_consents_pkey PRIMARY KEY (id);


--
-- Name: oauth_consents oauth_consents_user_client_unique; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_consents
    ADD CONSTRAINT oauth_consents_user_client_unique UNIQUE (user_id, client_id);


--
-- Name: one_time_tokens one_time_tokens_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.one_time_tokens
    ADD CONSTRAINT one_time_tokens_pkey PRIMARY KEY (id);


--
-- Name: refresh_tokens refresh_tokens_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.refresh_tokens
    ADD CONSTRAINT refresh_tokens_pkey PRIMARY KEY (id);


--
-- Name: refresh_tokens refresh_tokens_token_unique; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.refresh_tokens
    ADD CONSTRAINT refresh_tokens_token_unique UNIQUE (token);


--
-- Name: saml_providers saml_providers_entity_id_key; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.saml_providers
    ADD CONSTRAINT saml_providers_entity_id_key UNIQUE (entity_id);


--
-- Name: saml_providers saml_providers_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.saml_providers
    ADD CONSTRAINT saml_providers_pkey PRIMARY KEY (id);


--
-- Name: saml_relay_states saml_relay_states_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.saml_relay_states
    ADD CONSTRAINT saml_relay_states_pkey PRIMARY KEY (id);


--
-- Name: schema_migrations schema_migrations_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.schema_migrations
    ADD CONSTRAINT schema_migrations_pkey PRIMARY KEY (version);


--
-- Name: scim_tokens scim_tokens_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.scim_tokens
    ADD CONSTRAINT scim_tokens_pkey PRIMARY KEY (id);


--
-- Name: scim_users scim_users_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.scim_users
    ADD CONSTRAINT scim_users_pkey PRIMARY KEY (id);


--
-- Name: sessions sessions_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.sessions
    ADD CONSTRAINT sessions_pkey PRIMARY KEY (id);


--
-- Name: sso_domains sso_domains_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.sso_domains
    ADD CONSTRAINT sso_domains_pkey PRIMARY KEY (id);


--
-- Name: sso_providers sso_providers_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.sso_providers
    ADD CONSTRAINT sso_providers_pkey PRIMARY KEY (id);


--
-- Name: users users_phone_key; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.users
    ADD CONSTRAINT users_phone_key UNIQUE (phone);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: webauthn_challenges webauthn_challenges_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.webauthn_challenges
    ADD CONSTRAINT webauthn_challenges_pkey PRIMARY KEY (id);


--
-- Name: webauthn_credentials webauthn_credentials_pkey; Type: CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.webauthn_credentials
    ADD CONSTRAINT webauthn_credentials_pkey PRIMARY KEY (id);


--
-- Name: balance_history balance_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.balance_history
    ADD CONSTRAINT balance_history_pkey PRIMARY KEY (id);


--
-- Name: balance_history balance_history_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.balance_history
    ADD CONSTRAINT balance_history_request_id_key UNIQUE (request_id);


--
-- Name: financial_events financial_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_events
    ADD CONSTRAINT financial_events_pkey PRIMARY KEY (id);


--
-- Name: financial_events financial_events_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_events
    ADD CONSTRAINT financial_events_request_id_key UNIQUE (request_id);


--
-- Name: instruments instruments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.instruments
    ADD CONSTRAINT instruments_pkey PRIMARY KEY (symbol);


--
-- Name: liquidation_events liquidation_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.liquidation_events
    ADD CONSTRAINT liquidation_events_pkey PRIMARY KEY (id);


--
-- Name: liquidation_events liquidation_events_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.liquidation_events
    ADD CONSTRAINT liquidation_events_request_id_key UNIQUE (request_id);


--
-- Name: order_events order_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.order_events
    ADD CONSTRAINT order_events_pkey PRIMARY KEY (id);


--
-- Name: order_events order_events_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.order_events
    ADD CONSTRAINT order_events_request_id_key UNIQUE (request_id);


--
-- Name: orders orders_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.orders
    ADD CONSTRAINT orders_pkey PRIMARY KEY (id);


--
-- Name: profiles profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profiles
    ADD CONSTRAINT profiles_pkey PRIMARY KEY (id);


--
-- Name: trading_accounts trading_accounts_id_user_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trading_accounts
    ADD CONSTRAINT trading_accounts_id_user_id_key UNIQUE (id, user_id);


--
-- Name: trading_accounts trading_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trading_accounts
    ADD CONSTRAINT trading_accounts_pkey PRIMARY KEY (id);


--
-- Name: trading_accounts trading_accounts_user_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trading_accounts
    ADD CONSTRAINT trading_accounts_user_id_key UNIQUE (user_id);


--
-- Name: transactions transactions_balance_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_balance_request_id_key UNIQUE (balance_request_id);


--
-- Name: transactions transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_pkey PRIMARY KEY (id);


--
-- Name: wallets wallets_network_wallet_address_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.wallets
    ADD CONSTRAINT wallets_network_wallet_address_key UNIQUE (network, wallet_address);


--
-- Name: wallets wallets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.wallets
    ADD CONSTRAINT wallets_pkey PRIMARY KEY (id);


--
-- Name: bucket_lifecycle_states bucket_lifecycle_states_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.bucket_lifecycle_states
    ADD CONSTRAINT bucket_lifecycle_states_pkey PRIMARY KEY (bucket_id);


--
-- Name: buckets_analytics buckets_analytics_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.buckets_analytics
    ADD CONSTRAINT buckets_analytics_pkey PRIMARY KEY (id);


--
-- Name: buckets buckets_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.buckets
    ADD CONSTRAINT buckets_pkey PRIMARY KEY (id);


--
-- Name: buckets_vectors buckets_vectors_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.buckets_vectors
    ADD CONSTRAINT buckets_vectors_pkey PRIMARY KEY (id);


--
-- Name: lifecycle_abandoned_artifacts lifecycle_abandoned_artifacts_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.lifecycle_abandoned_artifacts
    ADD CONSTRAINT lifecycle_abandoned_artifacts_pkey PRIMARY KEY (bucket_id, key);


--
-- Name: migrations migrations_name_key; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.migrations
    ADD CONSTRAINT migrations_name_key UNIQUE (name);


--
-- Name: migrations migrations_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.migrations
    ADD CONSTRAINT migrations_pkey PRIMARY KEY (id);


--
-- Name: objects objects_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.objects
    ADD CONSTRAINT objects_pkey PRIMARY KEY (id);


--
-- Name: s3_multipart_uploads_parts s3_multipart_uploads_parts_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.s3_multipart_uploads_parts
    ADD CONSTRAINT s3_multipart_uploads_parts_pkey PRIMARY KEY (id);


--
-- Name: s3_multipart_uploads s3_multipart_uploads_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.s3_multipart_uploads
    ADD CONSTRAINT s3_multipart_uploads_pkey PRIMARY KEY (id);


--
-- Name: vector_indexes vector_indexes_pkey; Type: CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.vector_indexes
    ADD CONSTRAINT vector_indexes_pkey PRIMARY KEY (id);


--
-- Name: audit_logs_instance_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX audit_logs_instance_id_idx ON auth.audit_log_entries USING btree (instance_id);


--
-- Name: confirmation_token_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX confirmation_token_idx ON auth.users USING btree (confirmation_token) WHERE ((confirmation_token)::text !~ '^[0-9 ]*$'::text);


--
-- Name: custom_oauth_providers_created_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX custom_oauth_providers_created_at_idx ON auth.custom_oauth_providers USING btree (created_at);


--
-- Name: custom_oauth_providers_enabled_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX custom_oauth_providers_enabled_idx ON auth.custom_oauth_providers USING btree (enabled);


--
-- Name: custom_oauth_providers_identifier_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX custom_oauth_providers_identifier_idx ON auth.custom_oauth_providers USING btree (identifier);


--
-- Name: custom_oauth_providers_provider_type_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX custom_oauth_providers_provider_type_idx ON auth.custom_oauth_providers USING btree (provider_type);


--
-- Name: email_change_token_current_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX email_change_token_current_idx ON auth.users USING btree (email_change_token_current) WHERE ((email_change_token_current)::text !~ '^[0-9 ]*$'::text);


--
-- Name: email_change_token_new_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX email_change_token_new_idx ON auth.users USING btree (email_change_token_new) WHERE ((email_change_token_new)::text !~ '^[0-9 ]*$'::text);


--
-- Name: factor_id_created_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX factor_id_created_at_idx ON auth.mfa_factors USING btree (user_id, created_at);


--
-- Name: flow_state_created_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX flow_state_created_at_idx ON auth.flow_state USING btree (created_at DESC);


--
-- Name: identities_email_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX identities_email_idx ON auth.identities USING btree (email text_pattern_ops);


--
-- Name: INDEX identities_email_idx; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON INDEX auth.identities_email_idx IS 'Auth: Ensures indexed queries on the email column';


--
-- Name: identities_user_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX identities_user_id_idx ON auth.identities USING btree (user_id);


--
-- Name: idx_auth_code; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX idx_auth_code ON auth.flow_state USING btree (auth_code);


--
-- Name: idx_oauth_client_states_created_at; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX idx_oauth_client_states_created_at ON auth.oauth_client_states USING btree (created_at);


--
-- Name: idx_user_id_auth_method; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX idx_user_id_auth_method ON auth.flow_state USING btree (user_id, authentication_method);


--
-- Name: idx_users_created_at_desc; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX idx_users_created_at_desc ON auth.users USING btree (created_at DESC);


--
-- Name: idx_users_email; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX idx_users_email ON auth.users USING btree (email);


--
-- Name: idx_users_last_sign_in_at_desc; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX idx_users_last_sign_in_at_desc ON auth.users USING btree (last_sign_in_at DESC);


--
-- Name: idx_users_name; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX idx_users_name ON auth.users USING btree (((raw_user_meta_data ->> 'name'::text))) WHERE ((raw_user_meta_data ->> 'name'::text) IS NOT NULL);


--
-- Name: mfa_challenge_created_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX mfa_challenge_created_at_idx ON auth.mfa_challenges USING btree (created_at DESC);


--
-- Name: mfa_factors_user_friendly_name_unique; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX mfa_factors_user_friendly_name_unique ON auth.mfa_factors USING btree (friendly_name, user_id) WHERE (TRIM(BOTH FROM friendly_name) <> ''::text);


--
-- Name: mfa_factors_user_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX mfa_factors_user_id_idx ON auth.mfa_factors USING btree (user_id);


--
-- Name: mfa_recovery_codes_set_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX mfa_recovery_codes_set_id_idx ON auth.mfa_recovery_codes USING btree (mfa_recovery_code_set_id);


--
-- Name: oauth_auth_pending_exp_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX oauth_auth_pending_exp_idx ON auth.oauth_authorizations USING btree (expires_at) WHERE (status = 'pending'::auth.oauth_authorization_status);


--
-- Name: oauth_clients_deleted_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX oauth_clients_deleted_at_idx ON auth.oauth_clients USING btree (deleted_at);


--
-- Name: oauth_consents_active_client_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX oauth_consents_active_client_idx ON auth.oauth_consents USING btree (client_id) WHERE (revoked_at IS NULL);


--
-- Name: oauth_consents_active_user_client_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX oauth_consents_active_user_client_idx ON auth.oauth_consents USING btree (user_id, client_id) WHERE (revoked_at IS NULL);


--
-- Name: oauth_consents_user_order_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX oauth_consents_user_order_idx ON auth.oauth_consents USING btree (user_id, granted_at DESC);


--
-- Name: one_time_tokens_link_token_hash_hash_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX one_time_tokens_link_token_hash_hash_idx ON auth.one_time_tokens USING hash (link_token_hash);


--
-- Name: one_time_tokens_relates_to_hash_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX one_time_tokens_relates_to_hash_idx ON auth.one_time_tokens USING hash (relates_to);


--
-- Name: one_time_tokens_token_hash_hash_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX one_time_tokens_token_hash_hash_idx ON auth.one_time_tokens USING hash (token_hash);


--
-- Name: one_time_tokens_user_id_token_type_key; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX one_time_tokens_user_id_token_type_key ON auth.one_time_tokens USING btree (user_id, token_type);


--
-- Name: reauthentication_token_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX reauthentication_token_idx ON auth.users USING btree (reauthentication_token) WHERE ((reauthentication_token)::text !~ '^[0-9 ]*$'::text);


--
-- Name: recovery_token_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX recovery_token_idx ON auth.users USING btree (recovery_token) WHERE ((recovery_token)::text !~ '^[0-9 ]*$'::text);


--
-- Name: refresh_tokens_instance_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX refresh_tokens_instance_id_idx ON auth.refresh_tokens USING btree (instance_id);


--
-- Name: refresh_tokens_instance_id_user_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX refresh_tokens_instance_id_user_id_idx ON auth.refresh_tokens USING btree (instance_id, user_id);


--
-- Name: refresh_tokens_parent_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX refresh_tokens_parent_idx ON auth.refresh_tokens USING btree (parent);


--
-- Name: refresh_tokens_session_id_revoked_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX refresh_tokens_session_id_revoked_idx ON auth.refresh_tokens USING btree (session_id, revoked);


--
-- Name: refresh_tokens_updated_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX refresh_tokens_updated_at_idx ON auth.refresh_tokens USING btree (updated_at DESC);


--
-- Name: saml_providers_sso_provider_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX saml_providers_sso_provider_id_idx ON auth.saml_providers USING btree (sso_provider_id);


--
-- Name: saml_relay_states_created_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX saml_relay_states_created_at_idx ON auth.saml_relay_states USING btree (created_at DESC);


--
-- Name: saml_relay_states_for_email_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX saml_relay_states_for_email_idx ON auth.saml_relay_states USING btree (for_email);


--
-- Name: saml_relay_states_sso_provider_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX saml_relay_states_sso_provider_id_idx ON auth.saml_relay_states USING btree (sso_provider_id);


--
-- Name: scim_tokens_expires_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_tokens_expires_at_idx ON auth.scim_tokens USING btree (expires_at);


--
-- Name: scim_tokens_revoked_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_tokens_revoked_at_idx ON auth.scim_tokens USING btree (revoked_at);


--
-- Name: scim_tokens_sso_provider_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_tokens_sso_provider_id_idx ON auth.scim_tokens USING btree (sso_provider_id);


--
-- Name: scim_tokens_token_hash_key; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX scim_tokens_token_hash_key ON auth.scim_tokens USING btree (token_hash);


--
-- Name: scim_users_created_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_users_created_at_idx ON auth.scim_users USING btree (sso_provider_id, created_at, id) WHERE (deleted_at IS NULL);


--
-- Name: scim_users_deleted_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_users_deleted_at_idx ON auth.scim_users USING btree (deleted_at);


--
-- Name: scim_users_external_id_key; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX scim_users_external_id_key ON auth.scim_users USING btree (sso_provider_id, external_id) WHERE ((external_id IS NOT NULL) AND (deleted_at IS NULL));


--
-- Name: scim_users_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_users_id_idx ON auth.scim_users USING btree (sso_provider_id, id) WHERE (deleted_at IS NULL);


--
-- Name: scim_users_sso_provider_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_users_sso_provider_id_idx ON auth.scim_users USING btree (sso_provider_id);


--
-- Name: scim_users_updated_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_users_updated_at_idx ON auth.scim_users USING btree (sso_provider_id, updated_at, id) WHERE (deleted_at IS NULL);


--
-- Name: scim_users_user_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_users_user_id_idx ON auth.scim_users USING btree (user_id);


--
-- Name: scim_users_user_name_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX scim_users_user_name_idx ON auth.scim_users USING btree (sso_provider_id, user_name COLLATE "C", id) WHERE (deleted_at IS NULL);


--
-- Name: scim_users_user_name_key; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX scim_users_user_name_key ON auth.scim_users USING btree (sso_provider_id, user_name) WHERE (deleted_at IS NULL);


--
-- Name: sessions_not_after_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX sessions_not_after_idx ON auth.sessions USING btree (not_after DESC);


--
-- Name: sessions_oauth_client_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX sessions_oauth_client_id_idx ON auth.sessions USING btree (oauth_client_id);


--
-- Name: sessions_user_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX sessions_user_id_idx ON auth.sessions USING btree (user_id);


--
-- Name: sso_domains_domain_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX sso_domains_domain_idx ON auth.sso_domains USING btree (lower(domain));


--
-- Name: sso_domains_sso_provider_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX sso_domains_sso_provider_id_idx ON auth.sso_domains USING btree (sso_provider_id);


--
-- Name: sso_providers_resource_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX sso_providers_resource_id_idx ON auth.sso_providers USING btree (lower(resource_id));


--
-- Name: sso_providers_resource_id_pattern_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX sso_providers_resource_id_pattern_idx ON auth.sso_providers USING btree (resource_id text_pattern_ops);


--
-- Name: unique_phone_factor_per_user; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX unique_phone_factor_per_user ON auth.mfa_factors USING btree (user_id, phone);


--
-- Name: user_id_created_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX user_id_created_at_idx ON auth.sessions USING btree (user_id, created_at);


--
-- Name: users_email_partial_key; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX users_email_partial_key ON auth.users USING btree (email) WHERE (is_sso_user = false);


--
-- Name: INDEX users_email_partial_key; Type: COMMENT; Schema: auth; Owner: -
--

COMMENT ON INDEX auth.users_email_partial_key IS 'Auth: A partial unique index that applies only when is_sso_user is false';


--
-- Name: users_instance_id_email_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX users_instance_id_email_idx ON auth.users USING btree (instance_id, lower((email)::text));


--
-- Name: users_instance_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX users_instance_id_idx ON auth.users USING btree (instance_id);


--
-- Name: users_is_anonymous_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX users_is_anonymous_idx ON auth.users USING btree (is_anonymous);


--
-- Name: webauthn_challenges_expires_at_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX webauthn_challenges_expires_at_idx ON auth.webauthn_challenges USING btree (expires_at);


--
-- Name: webauthn_challenges_user_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX webauthn_challenges_user_id_idx ON auth.webauthn_challenges USING btree (user_id);


--
-- Name: webauthn_credentials_credential_id_key; Type: INDEX; Schema: auth; Owner: -
--

CREATE UNIQUE INDEX webauthn_credentials_credential_id_key ON auth.webauthn_credentials USING btree (credential_id);


--
-- Name: webauthn_credentials_user_id_idx; Type: INDEX; Schema: auth; Owner: -
--

CREATE INDEX webauthn_credentials_user_id_idx ON auth.webauthn_credentials USING btree (user_id);


--
-- Name: balance_history_account_changed_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX balance_history_account_changed_idx ON public.balance_history USING btree (account_id, changed_at DESC);


--
-- Name: balance_history_account_user_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX balance_history_account_user_fk_idx ON public.balance_history USING btree (account_id, user_id);


--
-- Name: balance_history_changed_by_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX balance_history_changed_by_fk_idx ON public.balance_history USING btree (changed_by);


--
-- Name: balance_history_order_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX balance_history_order_fk_idx ON public.balance_history USING btree (order_id);


--
-- Name: balance_history_user_changed_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX balance_history_user_changed_idx ON public.balance_history USING btree (user_id, changed_at DESC);


--
-- Name: financial_events_lease_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX financial_events_lease_idx ON public.financial_events USING btree (lease_expires_at) WHERE (status = 'processing'::text);


--
-- Name: financial_events_one_admin_decision_per_transaction; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX financial_events_one_admin_decision_per_transaction ON public.financial_events USING btree (transaction_id) WHERE ((transaction_id IS NOT NULL) AND (event_type = ANY (ARRAY['deposit_approval'::text, 'deposit_rejection'::text, 'withdrawal_approval'::text, 'withdrawal_rejection'::text])));


--
-- Name: financial_events_one_unfinished_per_transaction; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX financial_events_one_unfinished_per_transaction ON public.financial_events USING btree (transaction_id) WHERE ((transaction_id IS NOT NULL) AND (status = ANY (ARRAY['pending'::text, 'processing'::text, 'failed'::text])));


--
-- Name: financial_events_pending_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX financial_events_pending_idx ON public.financial_events USING btree (next_attempt_at, created_at) WHERE (status = 'pending'::text);


--
-- Name: financial_events_requested_by_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX financial_events_requested_by_fk_idx ON public.financial_events USING btree (requested_by);


--
-- Name: financial_events_transaction_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX financial_events_transaction_fk_idx ON public.financial_events USING btree (transaction_id);


--
-- Name: financial_events_transaction_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX financial_events_transaction_idx ON public.financial_events USING btree (transaction_id) WHERE (transaction_id IS NOT NULL);


--
-- Name: financial_events_user_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX financial_events_user_created_idx ON public.financial_events USING btree (user_id, created_at DESC);


--
-- Name: liquidation_events_account_user_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX liquidation_events_account_user_fk_idx ON public.liquidation_events USING btree (account_id, user_id);


--
-- Name: liquidation_events_one_active_per_account; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX liquidation_events_one_active_per_account ON public.liquidation_events USING btree (account_id) WHERE (status = ANY (ARRAY['pending'::text, 'processing'::text]));


--
-- Name: order_events_client_request_uidx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX order_events_client_request_uidx ON public.order_events USING btree (user_id, ((payload ->> 'client_request_id'::text))) WHERE ((event_type = 'place_order'::text) AND (payload ? 'client_request_id'::text));


--
-- Name: order_events_one_active_mutation_per_order; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX order_events_one_active_mutation_per_order ON public.order_events USING btree (order_id) WHERE ((event_type = ANY (ARRAY['modify_order'::text, 'cancel_order'::text, 'close_order'::text])) AND (status = ANY (ARRAY['pending'::text, 'processing'::text])));


--
-- Name: order_events_one_active_terminal_per_order; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX order_events_one_active_terminal_per_order ON public.order_events USING btree (order_id) WHERE ((event_type = ANY (ARRAY['cancel_order'::text, 'close_order'::text])) AND (status = ANY (ARRAY['pending'::text, 'processing'::text])));


--
-- Name: order_events_order_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX order_events_order_idx ON public.order_events USING btree (order_id) WHERE (order_id IS NOT NULL);


--
-- Name: order_events_pending_place_order_user_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX order_events_pending_place_order_user_idx ON public.order_events USING btree (user_id, created_at) WHERE ((event_type = 'place_order'::text) AND (status = 'pending'::text));


--
-- Name: order_events_user_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX order_events_user_created_idx ON public.order_events USING btree (user_id, created_at DESC);


--
-- Name: orders_account_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX orders_account_created_idx ON public.orders USING btree (account_id, created_at DESC);


--
-- Name: orders_account_status_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX orders_account_status_idx ON public.orders USING btree (account_id, status);


--
-- Name: orders_account_user_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX orders_account_user_fk_idx ON public.orders USING btree (account_id, user_id);


--
-- Name: orders_client_request_uidx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX orders_client_request_uidx ON public.orders USING btree (user_id, client_request_id) WHERE (client_request_id IS NOT NULL);


--
-- Name: orders_execution_request_uidx; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX orders_execution_request_uidx ON public.orders USING btree (execution_request_id) WHERE (execution_request_id IS NOT NULL);


--
-- Name: orders_symbol_status_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX orders_symbol_status_idx ON public.orders USING btree (symbol, status);


--
-- Name: orders_user_status_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX orders_user_status_idx ON public.orders USING btree (user_id, status);


--
-- Name: transactions_network_hash_unique; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX transactions_network_hash_unique ON public.transactions USING btree (network, transaction_hash) WHERE ((type = 'deposit'::text) AND (transaction_hash IS NOT NULL));


--
-- Name: transactions_reviewed_by_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX transactions_reviewed_by_fk_idx ON public.transactions USING btree (reviewed_by);


--
-- Name: transactions_status_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX transactions_status_created_idx ON public.transactions USING btree (status, created_at DESC);


--
-- Name: transactions_type_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX transactions_type_idx ON public.transactions USING btree (type);


--
-- Name: transactions_user_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX transactions_user_created_idx ON public.transactions USING btree (user_id, created_at DESC);


--
-- Name: transactions_wallet_fk_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX transactions_wallet_fk_idx ON public.transactions USING btree (wallet_id);


--
-- Name: bname; Type: INDEX; Schema: storage; Owner: -
--

CREATE UNIQUE INDEX bname ON storage.buckets USING btree (name);


--
-- Name: bucket_lifecycle_states_due_idx; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX bucket_lifecycle_states_due_idx ON storage.bucket_lifecycle_states USING btree (next_run_at, bucket_id) WHERE (next_run_at IS NOT NULL);


--
-- Name: buckets_analytics_unique_name_idx; Type: INDEX; Schema: storage; Owner: -
--

CREATE UNIQUE INDEX buckets_analytics_unique_name_idx ON storage.buckets_analytics USING btree (name) WHERE (deleted_at IS NULL);


--
-- Name: idx_multipart_uploads_list; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX idx_multipart_uploads_list ON storage.s3_multipart_uploads USING btree (bucket_id, key, created_at);


--
-- Name: idx_multipart_uploads_parts_upload_part; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX idx_multipart_uploads_parts_upload_part ON storage.s3_multipart_uploads_parts USING btree (upload_id, part_number);


--
-- Name: idx_objects_bucket_id_name; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX idx_objects_bucket_id_name ON storage.objects USING btree (bucket_id, name COLLATE "C");


--
-- Name: idx_objects_bucket_id_name_lower; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX idx_objects_bucket_id_name_lower ON storage.objects USING btree (bucket_id, lower(name) COLLATE "C");


--
-- Name: idx_objects_current_version; Type: INDEX; Schema: storage; Owner: -
--

CREATE UNIQUE INDEX idx_objects_current_version ON storage.objects USING btree (bucket_id, name COLLATE "C") WHERE (archived_at IS NULL);


--
-- Name: idx_objects_delete_markers; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX idx_objects_delete_markers ON storage.objects USING btree (bucket_id, name COLLATE "C") WHERE is_delete_marker;


--
-- Name: idx_objects_null_version; Type: INDEX; Schema: storage; Owner: -
--

CREATE UNIQUE INDEX idx_objects_null_version ON storage.objects USING btree (bucket_id, name COLLATE "C") WHERE (NOT is_versioned);


--
-- Name: lifecycle_abandoned_artifacts_attempted_at_idx; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX lifecycle_abandoned_artifacts_attempted_at_idx ON storage.lifecycle_abandoned_artifacts USING btree (attempted_at);


--
-- Name: name_prefix_search; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX name_prefix_search ON storage.objects USING btree (name text_pattern_ops);


--
-- Name: objects_archived_due_idx; Type: INDEX; Schema: storage; Owner: -
--

CREATE INDEX objects_archived_due_idx ON storage.objects USING btree (bucket_id, archived_at, name COLLATE "C") INCLUDE (id, version, is_delete_marker) WHERE (archived_at IS NOT NULL);


--
-- Name: objects_archived_order_uq; Type: INDEX; Schema: storage; Owner: -
--

CREATE UNIQUE INDEX objects_archived_order_uq ON storage.objects USING btree (bucket_id, name COLLATE "C", archived_at) WHERE (archived_at IS NOT NULL);


--
-- Name: objects_bucket_id_name_version_key; Type: INDEX; Schema: storage; Owner: -
--

CREATE UNIQUE INDEX objects_bucket_id_name_version_key ON storage.objects USING btree (bucket_id, name COLLATE "C", version) NULLS NOT DISTINCT;


--
-- Name: vector_indexes_name_bucket_id_idx; Type: INDEX; Schema: storage; Owner: -
--

CREATE UNIQUE INDEX vector_indexes_name_bucket_id_idx ON storage.vector_indexes USING btree (name, bucket_id);


--
-- Name: users on_auth_user_created_v2; Type: TRIGGER; Schema: auth; Owner: -
--

CREATE TRIGGER on_auth_user_created_v2 AFTER INSERT ON auth.users FOR EACH ROW EXECUTE FUNCTION public.handle_new_user_v2();


--
-- Name: users sync_profile_email_v2; Type: TRIGGER; Schema: auth; Owner: -
--

CREATE TRIGGER sync_profile_email_v2 AFTER UPDATE OF email ON auth.users FOR EACH ROW WHEN (((old.email)::text IS DISTINCT FROM (new.email)::text)) EXECUTE FUNCTION public.sync_profile_email_v2();


--
-- Name: balance_history balance_history_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER balance_history_updated_at BEFORE UPDATE ON public.balance_history FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: financial_events financial_events_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER financial_events_updated_at BEFORE UPDATE ON public.financial_events FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: instruments instruments_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER instruments_updated_at BEFORE UPDATE ON public.instruments FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: liquidation_events liquidation_events_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER liquidation_events_updated_at BEFORE UPDATE ON public.liquidation_events FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: order_events order_events_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER order_events_updated_at BEFORE UPDATE ON public.order_events FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: orders orders_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER orders_updated_at BEFORE UPDATE ON public.orders FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: orders orders_validate_local_first_transition; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER orders_validate_local_first_transition BEFORE INSERT OR UPDATE ON public.orders FOR EACH ROW EXECUTE FUNCTION public.validate_local_first_order_transition_v1();


--
-- Name: profiles profiles_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER profiles_updated_at BEFORE UPDATE ON public.profiles FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: trading_accounts trading_accounts_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trading_accounts_updated_at BEFORE UPDATE ON public.trading_accounts FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: transactions transactions_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER transactions_updated_at BEFORE UPDATE ON public.transactions FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: wallets wallets_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER wallets_updated_at BEFORE UPDATE ON public.wallets FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();


--
-- Name: buckets enforce_bucket_name_length_trigger; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER enforce_bucket_name_length_trigger BEFORE INSERT OR UPDATE OF name ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.enforce_bucket_name_length();


--
-- Name: buckets enforce_versioning_status_transition; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER enforce_versioning_status_transition BEFORE UPDATE OF versioning_status ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.enforce_versioning_status_transition();


--
-- Name: buckets protect_active_lifecycle_states; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER protect_active_lifecycle_states BEFORE DELETE ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.protect_active_lifecycle_states();


--
-- Name: buckets protect_bucket_control_insert; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER protect_bucket_control_insert BEFORE INSERT ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.protect_bucket_control_columns('service_role');


--
-- Name: buckets protect_bucket_control_update; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER protect_bucket_control_update BEFORE UPDATE OF lifecycle_configuration, lifecycle_configuration_generation ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.protect_bucket_control_columns();


--
-- Name: buckets protect_bucket_control_update_role; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER protect_bucket_control_update_role AFTER UPDATE OF lifecycle_configuration, lifecycle_configuration_generation ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.enforce_bucket_lifecycle_service_role('service_role');


--
-- Name: buckets protect_buckets_delete; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER protect_buckets_delete BEFORE DELETE ON storage.buckets FOR EACH STATEMENT EXECUTE FUNCTION storage.protect_delete();


--
-- Name: objects protect_objects_delete; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER protect_objects_delete BEFORE DELETE ON storage.objects FOR EACH STATEMENT EXECUTE FUNCTION storage.protect_delete();


--
-- Name: objects update_objects_updated_at; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER update_objects_updated_at BEFORE UPDATE ON storage.objects FOR EACH ROW EXECUTE FUNCTION storage.update_updated_at_column();


--
-- Name: buckets wake_lifecycle_on_policy_write; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER wake_lifecycle_on_policy_write AFTER INSERT OR UPDATE OF lifecycle_configuration_generation ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.wake_lifecycle_state();


--
-- Name: buckets wake_lifecycle_on_versioning_enable; Type: TRIGGER; Schema: storage; Owner: -
--

CREATE TRIGGER wake_lifecycle_on_versioning_enable AFTER UPDATE OF versioning_status ON storage.buckets FOR EACH ROW WHEN ((new.lifecycle_configuration IS NOT NULL)) EXECUTE FUNCTION storage.wake_lifecycle_state();


--
-- Name: identities identities_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.identities
    ADD CONSTRAINT identities_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: mfa_amr_claims mfa_amr_claims_session_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_amr_claims
    ADD CONSTRAINT mfa_amr_claims_session_id_fkey FOREIGN KEY (session_id) REFERENCES auth.sessions(id) ON DELETE CASCADE;


--
-- Name: mfa_challenges mfa_challenges_auth_factor_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_challenges
    ADD CONSTRAINT mfa_challenges_auth_factor_id_fkey FOREIGN KEY (factor_id) REFERENCES auth.mfa_factors(id) ON DELETE CASCADE;


--
-- Name: mfa_factors mfa_factors_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_factors
    ADD CONSTRAINT mfa_factors_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: mfa_recovery_code_sets mfa_recovery_code_sets_mfa_factor_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_recovery_code_sets
    ADD CONSTRAINT mfa_recovery_code_sets_mfa_factor_id_fkey FOREIGN KEY (mfa_factor_id) REFERENCES auth.mfa_factors(id) ON DELETE CASCADE;


--
-- Name: mfa_recovery_code_sets mfa_recovery_code_sets_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_recovery_code_sets
    ADD CONSTRAINT mfa_recovery_code_sets_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: mfa_recovery_codes mfa_recovery_codes_mfa_recovery_code_set_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.mfa_recovery_codes
    ADD CONSTRAINT mfa_recovery_codes_mfa_recovery_code_set_id_fkey FOREIGN KEY (mfa_recovery_code_set_id) REFERENCES auth.mfa_recovery_code_sets(id) ON DELETE CASCADE;


--
-- Name: oauth_authorizations oauth_authorizations_client_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_authorizations
    ADD CONSTRAINT oauth_authorizations_client_id_fkey FOREIGN KEY (client_id) REFERENCES auth.oauth_clients(id) ON DELETE CASCADE;


--
-- Name: oauth_authorizations oauth_authorizations_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_authorizations
    ADD CONSTRAINT oauth_authorizations_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: oauth_consents oauth_consents_client_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_consents
    ADD CONSTRAINT oauth_consents_client_id_fkey FOREIGN KEY (client_id) REFERENCES auth.oauth_clients(id) ON DELETE CASCADE;


--
-- Name: oauth_consents oauth_consents_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.oauth_consents
    ADD CONSTRAINT oauth_consents_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: one_time_tokens one_time_tokens_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.one_time_tokens
    ADD CONSTRAINT one_time_tokens_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: refresh_tokens refresh_tokens_session_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.refresh_tokens
    ADD CONSTRAINT refresh_tokens_session_id_fkey FOREIGN KEY (session_id) REFERENCES auth.sessions(id) ON DELETE CASCADE;


--
-- Name: saml_providers saml_providers_sso_provider_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.saml_providers
    ADD CONSTRAINT saml_providers_sso_provider_id_fkey FOREIGN KEY (sso_provider_id) REFERENCES auth.sso_providers(id) ON DELETE CASCADE;


--
-- Name: saml_relay_states saml_relay_states_flow_state_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.saml_relay_states
    ADD CONSTRAINT saml_relay_states_flow_state_id_fkey FOREIGN KEY (flow_state_id) REFERENCES auth.flow_state(id) ON DELETE CASCADE;


--
-- Name: saml_relay_states saml_relay_states_sso_provider_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.saml_relay_states
    ADD CONSTRAINT saml_relay_states_sso_provider_id_fkey FOREIGN KEY (sso_provider_id) REFERENCES auth.sso_providers(id) ON DELETE CASCADE;


--
-- Name: scim_tokens scim_tokens_sso_provider_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.scim_tokens
    ADD CONSTRAINT scim_tokens_sso_provider_id_fkey FOREIGN KEY (sso_provider_id) REFERENCES auth.sso_providers(id) ON DELETE CASCADE;


--
-- Name: scim_users scim_users_sso_provider_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.scim_users
    ADD CONSTRAINT scim_users_sso_provider_id_fkey FOREIGN KEY (sso_provider_id) REFERENCES auth.sso_providers(id) ON DELETE CASCADE;


--
-- Name: scim_users scim_users_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.scim_users
    ADD CONSTRAINT scim_users_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE SET NULL;


--
-- Name: sessions sessions_oauth_client_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.sessions
    ADD CONSTRAINT sessions_oauth_client_id_fkey FOREIGN KEY (oauth_client_id) REFERENCES auth.oauth_clients(id) ON DELETE CASCADE;


--
-- Name: sessions sessions_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.sessions
    ADD CONSTRAINT sessions_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: sso_domains sso_domains_sso_provider_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.sso_domains
    ADD CONSTRAINT sso_domains_sso_provider_id_fkey FOREIGN KEY (sso_provider_id) REFERENCES auth.sso_providers(id) ON DELETE CASCADE;


--
-- Name: webauthn_challenges webauthn_challenges_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.webauthn_challenges
    ADD CONSTRAINT webauthn_challenges_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: webauthn_credentials webauthn_credentials_user_id_fkey; Type: FK CONSTRAINT; Schema: auth; Owner: -
--

ALTER TABLE ONLY auth.webauthn_credentials
    ADD CONSTRAINT webauthn_credentials_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: balance_history balance_history_account_id_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.balance_history
    ADD CONSTRAINT balance_history_account_id_user_id_fkey FOREIGN KEY (account_id, user_id) REFERENCES public.trading_accounts(id, user_id);


--
-- Name: balance_history balance_history_changed_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.balance_history
    ADD CONSTRAINT balance_history_changed_by_fkey FOREIGN KEY (changed_by) REFERENCES public.profiles(id);


--
-- Name: balance_history balance_history_order_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.balance_history
    ADD CONSTRAINT balance_history_order_id_fkey FOREIGN KEY (order_id) REFERENCES public.orders(id);


--
-- Name: balance_history balance_history_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.balance_history
    ADD CONSTRAINT balance_history_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.profiles(id);


--
-- Name: financial_events financial_events_requested_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_events
    ADD CONSTRAINT financial_events_requested_by_fkey FOREIGN KEY (requested_by) REFERENCES public.profiles(id) ON DELETE RESTRICT;


--
-- Name: financial_events financial_events_transaction_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_events
    ADD CONSTRAINT financial_events_transaction_id_fkey FOREIGN KEY (transaction_id) REFERENCES public.transactions(id) ON DELETE RESTRICT;


--
-- Name: financial_events financial_events_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_events
    ADD CONSTRAINT financial_events_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.profiles(id) ON DELETE RESTRICT;


--
-- Name: liquidation_events liquidation_events_account_id_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.liquidation_events
    ADD CONSTRAINT liquidation_events_account_id_user_id_fkey FOREIGN KEY (account_id, user_id) REFERENCES public.trading_accounts(id, user_id) ON DELETE RESTRICT;


--
-- Name: order_events order_events_order_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.order_events
    ADD CONSTRAINT order_events_order_id_fkey FOREIGN KEY (order_id) REFERENCES public.orders(id) ON DELETE RESTRICT;


--
-- Name: order_events order_events_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.order_events
    ADD CONSTRAINT order_events_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.profiles(id) ON DELETE RESTRICT;


--
-- Name: orders orders_account_owner_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.orders
    ADD CONSTRAINT orders_account_owner_fk FOREIGN KEY (account_id, user_id) REFERENCES public.trading_accounts(id, user_id) ON DELETE RESTRICT;


--
-- Name: orders orders_symbol_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.orders
    ADD CONSTRAINT orders_symbol_fkey FOREIGN KEY (symbol) REFERENCES public.instruments(symbol);


--
-- Name: profiles profiles_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.profiles
    ADD CONSTRAINT profiles_id_fkey FOREIGN KEY (id) REFERENCES auth.users(id) ON DELETE CASCADE;


--
-- Name: trading_accounts trading_accounts_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trading_accounts
    ADD CONSTRAINT trading_accounts_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.profiles(id) ON DELETE RESTRICT;


--
-- Name: transactions transactions_reviewed_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_reviewed_by_fkey FOREIGN KEY (reviewed_by) REFERENCES public.profiles(id);


--
-- Name: transactions transactions_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.profiles(id);


--
-- Name: transactions transactions_wallet_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_wallet_id_fkey FOREIGN KEY (wallet_id) REFERENCES public.wallets(id) ON DELETE RESTRICT;


--
-- Name: bucket_lifecycle_states bucket_lifecycle_states_bucket_id_fkey; Type: FK CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.bucket_lifecycle_states
    ADD CONSTRAINT bucket_lifecycle_states_bucket_id_fkey FOREIGN KEY (bucket_id) REFERENCES storage.buckets(id) ON DELETE CASCADE;


--
-- Name: objects objects_bucketId_fkey; Type: FK CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.objects
    ADD CONSTRAINT "objects_bucketId_fkey" FOREIGN KEY (bucket_id) REFERENCES storage.buckets(id);


--
-- Name: s3_multipart_uploads s3_multipart_uploads_bucket_id_fkey; Type: FK CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.s3_multipart_uploads
    ADD CONSTRAINT s3_multipart_uploads_bucket_id_fkey FOREIGN KEY (bucket_id) REFERENCES storage.buckets(id);


--
-- Name: s3_multipart_uploads_parts s3_multipart_uploads_parts_bucket_id_fkey; Type: FK CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.s3_multipart_uploads_parts
    ADD CONSTRAINT s3_multipart_uploads_parts_bucket_id_fkey FOREIGN KEY (bucket_id) REFERENCES storage.buckets(id);


--
-- Name: s3_multipart_uploads_parts s3_multipart_uploads_parts_upload_id_fkey; Type: FK CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.s3_multipart_uploads_parts
    ADD CONSTRAINT s3_multipart_uploads_parts_upload_id_fkey FOREIGN KEY (upload_id) REFERENCES storage.s3_multipart_uploads(id) ON DELETE CASCADE;


--
-- Name: vector_indexes vector_indexes_bucket_id_fkey; Type: FK CONSTRAINT; Schema: storage; Owner: -
--

ALTER TABLE ONLY storage.vector_indexes
    ADD CONSTRAINT vector_indexes_bucket_id_fkey FOREIGN KEY (bucket_id) REFERENCES storage.buckets_vectors(id);


--
-- Name: audit_log_entries; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.audit_log_entries ENABLE ROW LEVEL SECURITY;

--
-- Name: flow_state; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.flow_state ENABLE ROW LEVEL SECURITY;

--
-- Name: identities; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.identities ENABLE ROW LEVEL SECURITY;

--
-- Name: instances; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.instances ENABLE ROW LEVEL SECURITY;

--
-- Name: mfa_amr_claims; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.mfa_amr_claims ENABLE ROW LEVEL SECURITY;

--
-- Name: mfa_challenges; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.mfa_challenges ENABLE ROW LEVEL SECURITY;

--
-- Name: mfa_factors; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.mfa_factors ENABLE ROW LEVEL SECURITY;

--
-- Name: one_time_tokens; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.one_time_tokens ENABLE ROW LEVEL SECURITY;

--
-- Name: refresh_tokens; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.refresh_tokens ENABLE ROW LEVEL SECURITY;

--
-- Name: saml_providers; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.saml_providers ENABLE ROW LEVEL SECURITY;

--
-- Name: saml_relay_states; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.saml_relay_states ENABLE ROW LEVEL SECURITY;

--
-- Name: schema_migrations; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.schema_migrations ENABLE ROW LEVEL SECURITY;

--
-- Name: sessions; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.sessions ENABLE ROW LEVEL SECURITY;

--
-- Name: sso_domains; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.sso_domains ENABLE ROW LEVEL SECURITY;

--
-- Name: sso_providers; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.sso_providers ENABLE ROW LEVEL SECURITY;

--
-- Name: users; Type: ROW SECURITY; Schema: auth; Owner: -
--

ALTER TABLE auth.users ENABLE ROW LEVEL SECURITY;

--
-- Name: balance_history; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.balance_history ENABLE ROW LEVEL SECURITY;

--
-- Name: balance_history balance_history_select_management; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY balance_history_select_management ON public.balance_history FOR SELECT TO authenticated USING (private.is_active_management_viewer_v1());


--
-- Name: balance_history balance_history_select_own; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY balance_history_select_own ON public.balance_history FOR SELECT TO authenticated USING ((user_id = ( SELECT auth.uid() AS uid)));


--
-- Name: financial_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.financial_events ENABLE ROW LEVEL SECURITY;

--
-- Name: financial_events financial_events_select_management; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY financial_events_select_management ON public.financial_events FOR SELECT TO authenticated USING (private.is_active_management_viewer_v1());


--
-- Name: instruments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.instruments ENABLE ROW LEVEL SECURITY;

--
-- Name: instruments instruments_read_authenticated; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY instruments_read_authenticated ON public.instruments FOR SELECT TO authenticated USING (true);


--
-- Name: liquidation_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.liquidation_events ENABLE ROW LEVEL SECURITY;

--
-- Name: liquidation_events liquidation_events_select_management; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY liquidation_events_select_management ON public.liquidation_events FOR SELECT TO authenticated USING (private.is_active_management_viewer_v1());


--
-- Name: order_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.order_events ENABLE ROW LEVEL SECURITY;

--
-- Name: order_events order_events_select_management; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY order_events_select_management ON public.order_events FOR SELECT TO authenticated USING (private.is_active_management_viewer_v1());


--
-- Name: orders; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;

--
-- Name: orders orders_select_management; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY orders_select_management ON public.orders FOR SELECT TO authenticated USING (private.is_active_management_viewer_v1());


--
-- Name: orders orders_select_own; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY orders_select_own ON public.orders FOR SELECT TO authenticated USING ((user_id = ( SELECT auth.uid() AS uid)));


--
-- Name: profiles; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;

--
-- Name: profiles profiles_select_management; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY profiles_select_management ON public.profiles FOR SELECT TO authenticated USING (private.is_active_management_viewer_v1());


--
-- Name: profiles profiles_select_own; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY profiles_select_own ON public.profiles FOR SELECT TO authenticated USING ((id = ( SELECT auth.uid() AS uid)));


--
-- Name: trading_accounts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.trading_accounts ENABLE ROW LEVEL SECURITY;

--
-- Name: trading_accounts trading_accounts_select_management; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY trading_accounts_select_management ON public.trading_accounts FOR SELECT TO authenticated USING (private.is_active_management_viewer_v1());


--
-- Name: trading_accounts trading_accounts_select_own; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY trading_accounts_select_own ON public.trading_accounts FOR SELECT TO authenticated USING ((user_id = ( SELECT auth.uid() AS uid)));


--
-- Name: transactions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.transactions ENABLE ROW LEVEL SECURITY;

--
-- Name: transactions transactions_select_own_or_admin; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY transactions_select_own_or_admin ON public.transactions FOR SELECT TO authenticated USING (((user_id = ( SELECT auth.uid() AS uid)) OR (EXISTS ( SELECT 1
   FROM public.profiles p
  WHERE ((p.id = ( SELECT auth.uid() AS uid)) AND (p.is_active = true) AND (p.role = ANY (ARRAY['admin'::text, 'deputy'::text])))))));


--
-- Name: wallets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.wallets ENABLE ROW LEVEL SECURITY;

--
-- Name: wallets wallets_select_active; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY wallets_select_active ON public.wallets FOR SELECT TO authenticated USING ((is_active = true));


--
-- Name: bucket_lifecycle_states; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.bucket_lifecycle_states ENABLE ROW LEVEL SECURITY;

--
-- Name: buckets; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.buckets ENABLE ROW LEVEL SECURITY;

--
-- Name: buckets_analytics; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.buckets_analytics ENABLE ROW LEVEL SECURITY;

--
-- Name: buckets_vectors; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.buckets_vectors ENABLE ROW LEVEL SECURITY;

--
-- Name: lifecycle_abandoned_artifacts; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.lifecycle_abandoned_artifacts ENABLE ROW LEVEL SECURITY;

--
-- Name: migrations; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.migrations ENABLE ROW LEVEL SECURITY;

--
-- Name: objects; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;

--
-- Name: s3_multipart_uploads; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.s3_multipart_uploads ENABLE ROW LEVEL SECURITY;

--
-- Name: s3_multipart_uploads_parts; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.s3_multipart_uploads_parts ENABLE ROW LEVEL SECURITY;

--
-- Name: vector_indexes; Type: ROW SECURITY; Schema: storage; Owner: -
--

ALTER TABLE storage.vector_indexes ENABLE ROW LEVEL SECURITY;

--
-- Name: SCHEMA auth; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA auth TO anon;
GRANT USAGE ON SCHEMA auth TO authenticated;
GRANT USAGE ON SCHEMA auth TO service_role;
GRANT ALL ON SCHEMA auth TO supabase_auth_admin;
GRANT ALL ON SCHEMA auth TO dashboard_user;
GRANT USAGE ON SCHEMA auth TO postgres;


--
-- Name: SCHEMA extensions; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA extensions TO anon;
GRANT USAGE ON SCHEMA extensions TO authenticated;
GRANT USAGE ON SCHEMA extensions TO service_role;
GRANT ALL ON SCHEMA extensions TO dashboard_user;


--
-- Name: SCHEMA private; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA private TO authenticated;


--
-- Name: SCHEMA public; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA public TO postgres;
GRANT USAGE ON SCHEMA public TO anon;
GRANT USAGE ON SCHEMA public TO authenticated;
GRANT USAGE ON SCHEMA public TO service_role;


--
-- Name: SCHEMA storage; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA storage TO postgres WITH GRANT OPTION;
GRANT USAGE ON SCHEMA storage TO anon;
GRANT USAGE ON SCHEMA storage TO authenticated;
GRANT USAGE ON SCHEMA storage TO service_role;
GRANT ALL ON SCHEMA storage TO supabase_storage_admin WITH GRANT OPTION;
GRANT ALL ON SCHEMA storage TO dashboard_user;


--
-- Name: SCHEMA vault; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA vault TO postgres WITH GRANT OPTION;
GRANT USAGE ON SCHEMA vault TO service_role;


--
-- Name: FUNCTION email(); Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON FUNCTION auth.email() TO dashboard_user;


--
-- Name: FUNCTION jwt(); Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON FUNCTION auth.jwt() TO postgres;
GRANT ALL ON FUNCTION auth.jwt() TO dashboard_user;


--
-- Name: FUNCTION role(); Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON FUNCTION auth.role() TO dashboard_user;


--
-- Name: FUNCTION uid(); Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON FUNCTION auth.uid() TO dashboard_user;


--
-- Name: FUNCTION grant_pg_cron_access(); Type: ACL; Schema: extensions; Owner: -
--

REVOKE ALL ON FUNCTION extensions.grant_pg_cron_access() FROM supabase_admin;
GRANT ALL ON FUNCTION extensions.grant_pg_cron_access() TO supabase_admin WITH GRANT OPTION;
GRANT ALL ON FUNCTION extensions.grant_pg_cron_access() TO dashboard_user;


--
-- Name: FUNCTION grant_pg_graphql_access(); Type: ACL; Schema: extensions; Owner: -
--

GRANT ALL ON FUNCTION extensions.grant_pg_graphql_access() TO postgres WITH GRANT OPTION;


--
-- Name: FUNCTION grant_pg_net_access(); Type: ACL; Schema: extensions; Owner: -
--

REVOKE ALL ON FUNCTION extensions.grant_pg_net_access() FROM supabase_admin;
GRANT ALL ON FUNCTION extensions.grant_pg_net_access() TO supabase_admin WITH GRANT OPTION;
GRANT ALL ON FUNCTION extensions.grant_pg_net_access() TO dashboard_user;


--
-- Name: FUNCTION pgrst_ddl_watch(); Type: ACL; Schema: extensions; Owner: -
--

GRANT ALL ON FUNCTION extensions.pgrst_ddl_watch() TO postgres WITH GRANT OPTION;


--
-- Name: FUNCTION pgrst_drop_watch(); Type: ACL; Schema: extensions; Owner: -
--

GRANT ALL ON FUNCTION extensions.pgrst_drop_watch() TO postgres WITH GRANT OPTION;


--
-- Name: FUNCTION set_graphql_placeholder(); Type: ACL; Schema: extensions; Owner: -
--

GRANT ALL ON FUNCTION extensions.set_graphql_placeholder() TO postgres WITH GRANT OPTION;


--
-- Name: FUNCTION admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid); Type: ACL; Schema: private; Owner: -
--

REVOKE ALL ON FUNCTION private.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION private.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid) TO authenticated;


--
-- Name: FUNCTION admin_retry_failed_financial_event_v1(p_request_id uuid); Type: ACL; Schema: private; Owner: -
--

REVOKE ALL ON FUNCTION private.admin_retry_failed_financial_event_v1(p_request_id uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION private.admin_retry_failed_financial_event_v1(p_request_id uuid) TO authenticated;


--
-- Name: FUNCTION admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text); Type: ACL; Schema: private; Owner: -
--

REVOKE ALL ON FUNCTION private.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text) FROM PUBLIC;
GRANT ALL ON FUNCTION private.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text) TO authenticated;


--
-- Name: FUNCTION apply_financial_event_now_v1(p_request_id uuid, p_expected_account_version bigint); Type: ACL; Schema: private; Owner: -
--

REVOKE ALL ON FUNCTION private.apply_financial_event_now_v1(p_request_id uuid, p_expected_account_version bigint) FROM PUBLIC;


--
-- Name: FUNCTION is_active_management_viewer_v1(); Type: ACL; Schema: private; Owner: -
--

REVOKE ALL ON FUNCTION private.is_active_management_viewer_v1() FROM PUBLIC;
GRANT ALL ON FUNCTION private.is_active_management_viewer_v1() TO authenticated;


--
-- Name: FUNCTION request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text); Type: ACL; Schema: private; Owner: -
--

REVOKE ALL ON FUNCTION private.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text) FROM PUBLIC;
GRANT ALL ON FUNCTION private.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text) TO authenticated;


--
-- Name: FUNCTION request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text); Type: ACL; Schema: private; Owner: -
--

REVOKE ALL ON FUNCTION private.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text) FROM PUBLIC;
GRANT ALL ON FUNCTION private.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text) TO authenticated;


--
-- Name: FUNCTION admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION public.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid) TO authenticated;


--
-- Name: FUNCTION admin_retry_failed_financial_event_v1(p_request_id uuid); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.admin_retry_failed_financial_event_v1(p_request_id uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION public.admin_retry_failed_financial_event_v1(p_request_id uuid) TO authenticated;


--
-- Name: FUNCTION admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text) FROM PUBLIC;
GRANT ALL ON FUNCTION public.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text) TO authenticated;


--
-- Name: FUNCTION engine_apply_financial_event_v1(p_request_id uuid, p_worker_id text, p_expected_account_version bigint, p_reject_reason text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.engine_apply_financial_event_v1(p_request_id uuid, p_worker_id text, p_expected_account_version bigint, p_reject_reason text) FROM PUBLIC;


--
-- Name: FUNCTION engine_bootstrap_account_v1(p_user_id uuid); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.engine_bootstrap_account_v1(p_user_id uuid) FROM PUBLIC;
GRANT ALL ON FUNCTION public.engine_bootstrap_account_v1(p_user_id uuid) TO service_role;


--
-- Name: TABLE financial_events; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.financial_events TO service_role;
GRANT SELECT ON TABLE public.financial_events TO authenticated;


--
-- Name: FUNCTION engine_claim_financial_events_v1(p_worker_id text, p_batch_size integer, p_lease_seconds integer); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.engine_claim_financial_events_v1(p_worker_id text, p_batch_size integer, p_lease_seconds integer) FROM PUBLIC;


--
-- Name: FUNCTION engine_complete_financial_event_v1(p_request_id uuid, p_worker_id text, p_outcome text, p_reason text, p_expected_account_version bigint, p_account_snapshot jsonb); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.engine_complete_financial_event_v1(p_request_id uuid, p_worker_id text, p_outcome text, p_reason text, p_expected_account_version bigint, p_account_snapshot jsonb) FROM PUBLIC;


--
-- Name: FUNCTION engine_fail_financial_event_v1(p_request_id uuid, p_worker_id text, p_error text, p_retry_delay_seconds integer); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.engine_fail_financial_event_v1(p_request_id uuid, p_worker_id text, p_error text, p_retry_delay_seconds integer) FROM PUBLIC;


--
-- Name: FUNCTION engine_register_order_intent_v1(p_intent jsonb); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.engine_register_order_intent_v1(p_intent jsonb) FROM PUBLIC;
GRANT ALL ON FUNCTION public.engine_register_order_intent_v1(p_intent jsonb) TO service_role;


--
-- Name: FUNCTION engine_reject_order_intent_v1(p_request_id uuid, p_user_id uuid, p_error text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.engine_reject_order_intent_v1(p_request_id uuid, p_user_id uuid, p_error text) FROM PUBLIC;
GRANT ALL ON FUNCTION public.engine_reject_order_intent_v1(p_request_id uuid, p_user_id uuid, p_error text) TO service_role;


--
-- Name: FUNCTION engine_renew_financial_event_v1(p_request_id uuid, p_worker_id text, p_lease_seconds integer); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.engine_renew_financial_event_v1(p_request_id uuid, p_worker_id text, p_lease_seconds integer) FROM PUBLIC;


--
-- Name: FUNCTION handle_new_user_v2(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.handle_new_user_v2() FROM PUBLIC;


--
-- Name: FUNCTION request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text) FROM PUBLIC;
GRANT ALL ON FUNCTION public.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text) TO authenticated;


--
-- Name: FUNCTION request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text) FROM PUBLIC;
GRANT ALL ON FUNCTION public.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text) TO authenticated;


--
-- Name: FUNCTION rls_auto_enable(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.rls_auto_enable() FROM PUBLIC;


--
-- Name: FUNCTION set_updated_at(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.set_updated_at() FROM PUBLIC;


--
-- Name: FUNCTION sync_engine_liquidation_result_v1(p_sync_payload jsonb); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.sync_engine_liquidation_result_v1(p_sync_payload jsonb) FROM PUBLIC;
GRANT ALL ON FUNCTION public.sync_engine_liquidation_result_v1(p_sync_payload jsonb) TO service_role;


--
-- Name: FUNCTION sync_engine_order_result_v1(p_sync_payload jsonb); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.sync_engine_order_result_v1(p_sync_payload jsonb) FROM PUBLIC;
GRANT ALL ON FUNCTION public.sync_engine_order_result_v1(p_sync_payload jsonb) TO service_role;


--
-- Name: FUNCTION sync_engine_pending_fill_v1(p_sync_payload jsonb); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.sync_engine_pending_fill_v1(p_sync_payload jsonb) FROM PUBLIC;
GRANT ALL ON FUNCTION public.sync_engine_pending_fill_v1(p_sync_payload jsonb) TO service_role;


--
-- Name: FUNCTION sync_profile_email_v2(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.sync_profile_email_v2() FROM PUBLIC;


--
-- Name: FUNCTION validate_local_first_order_transition_v1(); Type: ACL; Schema: public; Owner: -
--

REVOKE ALL ON FUNCTION public.validate_local_first_order_transition_v1() FROM PUBLIC;


--
-- Name: FUNCTION delete_lifecycle_objects(object_ids uuid[]); Type: ACL; Schema: storage; Owner: -
--

REVOKE ALL ON FUNCTION storage.delete_lifecycle_objects(object_ids uuid[]) FROM PUBLIC;
GRANT ALL ON FUNCTION storage.delete_lifecycle_objects(object_ids uuid[]) TO service_role;


--
-- Name: FUNCTION protect_active_lifecycle_states(); Type: ACL; Schema: storage; Owner: -
--

REVOKE ALL ON FUNCTION storage.protect_active_lifecycle_states() FROM PUBLIC;


--
-- Name: FUNCTION reconcile_lifecycle_state(target_bucket_id text, policy_changed boolean); Type: ACL; Schema: storage; Owner: -
--

REVOKE ALL ON FUNCTION storage.reconcile_lifecycle_state(target_bucket_id text, policy_changed boolean) FROM PUBLIC;
GRANT ALL ON FUNCTION storage.reconcile_lifecycle_state(target_bucket_id text, policy_changed boolean) TO service_role;


--
-- Name: FUNCTION wake_lifecycle_state(); Type: ACL; Schema: storage; Owner: -
--

REVOKE ALL ON FUNCTION storage.wake_lifecycle_state() FROM PUBLIC;


--
-- Name: TABLE audit_log_entries; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.audit_log_entries TO dashboard_user;
GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.audit_log_entries TO postgres;
GRANT SELECT ON TABLE auth.audit_log_entries TO postgres WITH GRANT OPTION;


--
-- Name: TABLE custom_oauth_providers; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.custom_oauth_providers TO postgres;
GRANT ALL ON TABLE auth.custom_oauth_providers TO dashboard_user;


--
-- Name: TABLE flow_state; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.flow_state TO postgres;
GRANT SELECT ON TABLE auth.flow_state TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.flow_state TO dashboard_user;


--
-- Name: TABLE identities; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.identities TO postgres;
GRANT SELECT ON TABLE auth.identities TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.identities TO dashboard_user;


--
-- Name: TABLE instances; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.instances TO dashboard_user;
GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.instances TO postgres;
GRANT SELECT ON TABLE auth.instances TO postgres WITH GRANT OPTION;


--
-- Name: TABLE mfa_amr_claims; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.mfa_amr_claims TO postgres;
GRANT SELECT ON TABLE auth.mfa_amr_claims TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.mfa_amr_claims TO dashboard_user;


--
-- Name: TABLE mfa_challenges; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.mfa_challenges TO postgres;
GRANT SELECT ON TABLE auth.mfa_challenges TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.mfa_challenges TO dashboard_user;


--
-- Name: TABLE mfa_factors; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.mfa_factors TO postgres;
GRANT SELECT ON TABLE auth.mfa_factors TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.mfa_factors TO dashboard_user;


--
-- Name: TABLE mfa_recovery_code_sets; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.mfa_recovery_code_sets TO postgres;
GRANT ALL ON TABLE auth.mfa_recovery_code_sets TO dashboard_user;


--
-- Name: TABLE mfa_recovery_codes; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.mfa_recovery_codes TO postgres;
GRANT ALL ON TABLE auth.mfa_recovery_codes TO dashboard_user;


--
-- Name: TABLE oauth_authorizations; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.oauth_authorizations TO postgres;
GRANT ALL ON TABLE auth.oauth_authorizations TO dashboard_user;


--
-- Name: TABLE oauth_client_states; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.oauth_client_states TO postgres;
GRANT ALL ON TABLE auth.oauth_client_states TO dashboard_user;


--
-- Name: TABLE oauth_clients; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.oauth_clients TO postgres;
GRANT ALL ON TABLE auth.oauth_clients TO dashboard_user;


--
-- Name: TABLE oauth_consents; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.oauth_consents TO postgres;
GRANT ALL ON TABLE auth.oauth_consents TO dashboard_user;


--
-- Name: TABLE one_time_tokens; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.one_time_tokens TO postgres;
GRANT SELECT ON TABLE auth.one_time_tokens TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.one_time_tokens TO dashboard_user;


--
-- Name: TABLE refresh_tokens; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.refresh_tokens TO dashboard_user;
GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.refresh_tokens TO postgres;
GRANT SELECT ON TABLE auth.refresh_tokens TO postgres WITH GRANT OPTION;


--
-- Name: SEQUENCE refresh_tokens_id_seq; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON SEQUENCE auth.refresh_tokens_id_seq TO dashboard_user;
GRANT ALL ON SEQUENCE auth.refresh_tokens_id_seq TO postgres;


--
-- Name: TABLE saml_providers; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.saml_providers TO postgres;
GRANT SELECT ON TABLE auth.saml_providers TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.saml_providers TO dashboard_user;


--
-- Name: TABLE saml_relay_states; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.saml_relay_states TO postgres;
GRANT SELECT ON TABLE auth.saml_relay_states TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.saml_relay_states TO dashboard_user;


--
-- Name: TABLE schema_migrations; Type: ACL; Schema: auth; Owner: -
--

GRANT SELECT ON TABLE auth.schema_migrations TO postgres WITH GRANT OPTION;


--
-- Name: TABLE scim_tokens; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.scim_tokens TO postgres;
GRANT ALL ON TABLE auth.scim_tokens TO dashboard_user;


--
-- Name: TABLE scim_users; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.scim_users TO postgres;
GRANT ALL ON TABLE auth.scim_users TO dashboard_user;


--
-- Name: TABLE sessions; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.sessions TO postgres;
GRANT SELECT ON TABLE auth.sessions TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.sessions TO dashboard_user;


--
-- Name: TABLE sso_domains; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.sso_domains TO postgres;
GRANT SELECT ON TABLE auth.sso_domains TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.sso_domains TO dashboard_user;


--
-- Name: TABLE sso_providers; Type: ACL; Schema: auth; Owner: -
--

GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.sso_providers TO postgres;
GRANT SELECT ON TABLE auth.sso_providers TO postgres WITH GRANT OPTION;
GRANT ALL ON TABLE auth.sso_providers TO dashboard_user;


--
-- Name: TABLE users; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.users TO dashboard_user;
GRANT INSERT,REFERENCES,DELETE,TRIGGER,TRUNCATE,MAINTAIN,UPDATE ON TABLE auth.users TO postgres;
GRANT SELECT ON TABLE auth.users TO postgres WITH GRANT OPTION;


--
-- Name: TABLE webauthn_challenges; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.webauthn_challenges TO postgres;
GRANT ALL ON TABLE auth.webauthn_challenges TO dashboard_user;


--
-- Name: TABLE webauthn_credentials; Type: ACL; Schema: auth; Owner: -
--

GRANT ALL ON TABLE auth.webauthn_credentials TO postgres;
GRANT ALL ON TABLE auth.webauthn_credentials TO dashboard_user;


--
-- Name: TABLE balance_history; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.balance_history TO authenticated;
GRANT ALL ON TABLE public.balance_history TO service_role;


--
-- Name: TABLE instruments; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.instruments TO authenticated;
GRANT ALL ON TABLE public.instruments TO service_role;


--
-- Name: TABLE liquidation_events; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.liquidation_events TO service_role;
GRANT SELECT ON TABLE public.liquidation_events TO authenticated;


--
-- Name: TABLE order_events; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.order_events TO service_role;
GRANT SELECT ON TABLE public.order_events TO authenticated;


--
-- Name: TABLE orders; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.orders TO authenticated;
GRANT ALL ON TABLE public.orders TO service_role;


--
-- Name: TABLE profiles; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.profiles TO authenticated;
GRANT ALL ON TABLE public.profiles TO service_role;


--
-- Name: TABLE trading_accounts; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.trading_accounts TO authenticated;
GRANT ALL ON TABLE public.trading_accounts TO service_role;


--
-- Name: TABLE transactions; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.transactions TO authenticated;
GRANT ALL ON TABLE public.transactions TO service_role;


--
-- Name: TABLE wallets; Type: ACL; Schema: public; Owner: -
--

GRANT SELECT ON TABLE public.wallets TO authenticated;
GRANT ALL ON TABLE public.wallets TO service_role;


--
-- Name: TABLE bucket_lifecycle_states; Type: ACL; Schema: storage; Owner: -
--

GRANT ALL ON TABLE storage.bucket_lifecycle_states TO service_role;
GRANT SELECT ON TABLE storage.bucket_lifecycle_states TO postgres;


--
-- Name: TABLE buckets; Type: ACL; Schema: storage; Owner: -
--

REVOKE ALL ON TABLE storage.buckets FROM supabase_storage_admin;
GRANT ALL ON TABLE storage.buckets TO supabase_storage_admin WITH GRANT OPTION;
GRANT ALL ON TABLE storage.buckets TO service_role;
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE storage.buckets TO authenticated;
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE storage.buckets TO anon;
GRANT ALL ON TABLE storage.buckets TO postgres WITH GRANT OPTION;


--
-- Name: TABLE buckets_analytics; Type: ACL; Schema: storage; Owner: -
--

GRANT ALL ON TABLE storage.buckets_analytics TO service_role;
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE storage.buckets_analytics TO authenticated;
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE storage.buckets_analytics TO anon;


--
-- Name: TABLE buckets_vectors; Type: ACL; Schema: storage; Owner: -
--

GRANT SELECT ON TABLE storage.buckets_vectors TO service_role;
GRANT SELECT ON TABLE storage.buckets_vectors TO anon;
GRANT SELECT ON TABLE storage.buckets_vectors TO authenticated;


--
-- Name: TABLE lifecycle_abandoned_artifacts; Type: ACL; Schema: storage; Owner: -
--

GRANT ALL ON TABLE storage.lifecycle_abandoned_artifacts TO service_role;
GRANT SELECT ON TABLE storage.lifecycle_abandoned_artifacts TO postgres;


--
-- Name: TABLE objects; Type: ACL; Schema: storage; Owner: -
--

REVOKE ALL ON TABLE storage.objects FROM supabase_storage_admin;
GRANT ALL ON TABLE storage.objects TO supabase_storage_admin WITH GRANT OPTION;
GRANT ALL ON TABLE storage.objects TO service_role;
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE storage.objects TO authenticated;
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE storage.objects TO anon;
GRANT ALL ON TABLE storage.objects TO postgres WITH GRANT OPTION;


--
-- Name: TABLE s3_multipart_uploads; Type: ACL; Schema: storage; Owner: -
--

GRANT ALL ON TABLE storage.s3_multipart_uploads TO service_role;
GRANT SELECT ON TABLE storage.s3_multipart_uploads TO authenticated;
GRANT SELECT ON TABLE storage.s3_multipart_uploads TO anon;


--
-- Name: TABLE s3_multipart_uploads_parts; Type: ACL; Schema: storage; Owner: -
--

GRANT ALL ON TABLE storage.s3_multipart_uploads_parts TO service_role;
GRANT SELECT ON TABLE storage.s3_multipart_uploads_parts TO authenticated;
GRANT SELECT ON TABLE storage.s3_multipart_uploads_parts TO anon;


--
-- Name: TABLE vector_indexes; Type: ACL; Schema: storage; Owner: -
--

GRANT SELECT ON TABLE storage.vector_indexes TO service_role;
GRANT SELECT ON TABLE storage.vector_indexes TO anon;
GRANT SELECT ON TABLE storage.vector_indexes TO authenticated;


--
-- Name: DEFAULT PRIVILEGES FOR SEQUENCES; Type: DEFAULT ACL; Schema: auth; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_auth_admin IN SCHEMA auth GRANT ALL ON SEQUENCES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_auth_admin IN SCHEMA auth GRANT ALL ON SEQUENCES TO dashboard_user;


--
-- Name: DEFAULT PRIVILEGES FOR FUNCTIONS; Type: DEFAULT ACL; Schema: auth; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_auth_admin IN SCHEMA auth GRANT ALL ON FUNCTIONS TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_auth_admin IN SCHEMA auth GRANT ALL ON FUNCTIONS TO dashboard_user;


--
-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: auth; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_auth_admin IN SCHEMA auth GRANT ALL ON TABLES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_auth_admin IN SCHEMA auth GRANT ALL ON TABLES TO dashboard_user;


--
-- Name: DEFAULT PRIVILEGES FOR SEQUENCES; Type: DEFAULT ACL; Schema: extensions; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA extensions GRANT ALL ON SEQUENCES TO postgres WITH GRANT OPTION;


--
-- Name: DEFAULT PRIVILEGES FOR FUNCTIONS; Type: DEFAULT ACL; Schema: extensions; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA extensions GRANT ALL ON FUNCTIONS TO postgres WITH GRANT OPTION;


--
-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: extensions; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA extensions GRANT ALL ON TABLES TO postgres WITH GRANT OPTION;


--
-- Name: DEFAULT PRIVILEGES FOR SEQUENCES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO postgres;


--
-- Name: DEFAULT PRIVILEGES FOR SEQUENCES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON SEQUENCES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON SEQUENCES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON SEQUENCES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON SEQUENCES TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR FUNCTIONS; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO postgres;


--
-- Name: DEFAULT PRIVILEGES FOR FUNCTIONS; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON FUNCTIONS TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON FUNCTIONS TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON FUNCTIONS TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT REFERENCES,TRIGGER,TRUNCATE,MAINTAIN ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT REFERENCES,TRIGGER,TRUNCATE,MAINTAIN ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT REFERENCES,TRIGGER,TRUNCATE,MAINTAIN ON TABLES TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON TABLES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON TABLES TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR SEQUENCES; Type: DEFAULT ACL; Schema: storage; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON SEQUENCES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON SEQUENCES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON SEQUENCES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON SEQUENCES TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR FUNCTIONS; Type: DEFAULT ACL; Schema: storage; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON FUNCTIONS TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON FUNCTIONS TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON FUNCTIONS TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON FUNCTIONS TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: storage; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON TABLES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA storage GRANT ALL ON TABLES TO service_role;


--
-- PostgreSQL database dump complete
--

\unrestrict jZIhWczgD6yaMfM999a5hb6JI0bQF2IqfaG9BO1FFzSHPLCf92RZVRktauSVYjN

