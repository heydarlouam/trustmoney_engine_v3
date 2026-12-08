-- Fix the existing order sync function's comparison between orders.client_request_id
-- (text) and the request UUID parsed from the sync payload.
DO $migration$
DECLARE
    v_definition text;
    v_old text := 'v_order.client_request_id=v_request_id THEN';
    v_new text := 'v_order.client_request_id=v_request_id::text THEN';
    v_old_count integer;
BEGIN
    v_definition := pg_catalog.pg_get_functiondef(
        'public.sync_engine_order_result_v1(jsonb)'::regprocedure
    );
    v_old_count := (
        pg_catalog.length(v_definition)
        - pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_old_count <> 2 THEN
        RAISE EXCEPTION 'Unexpected client request ID comparison count: %',v_old_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);
    EXECUTE v_definition;
END;
$migration$;
