-- Fix the balance-history request identifier in the financial completion RPC.
-- The live function references an undeclared v_request_id variable in its
-- balance_history INSERT. Replace that single token with the function argument.
DO $migration$
DECLARE
    v_definition text;
    v_old text := 'NULL,v_request_id';
    v_new text := 'NULL,p_request_id';
    v_occurrences integer;
BEGIN
    SELECT pg_catalog.pg_get_functiondef(
        'public.engine_complete_financial_event_v1(uuid,text,text,text,bigint,jsonb)'::regprocedure
    ) INTO v_definition;

    v_occurrences := (
        pg_catalog.length(v_definition)
        - pg_catalog.length(pg_catalog.replace(v_definition, v_old, ''))
    ) / pg_catalog.length(v_old);

    IF v_occurrences <> 1 THEN
        RAISE EXCEPTION
            'Expected exactly one financial completion request-id typo, found %',
            v_occurrences;
    END IF;

    v_definition := pg_catalog.replace(v_definition, v_old, v_new);
    EXECUTE v_definition;
END;
$migration$;
