ALTER TABLE public.order_events
    DROP CONSTRAINT order_events_event_type_check;
ALTER TABLE public.order_events
    ADD CONSTRAINT order_events_event_type_check
    CHECK (event_type = ANY (ARRAY[
        'place_order'::text,
        'modify_order'::text,
        'cancel_order'::text,
        'close_order'::text,
        'pending_fill'::text,
        'reject_pending_order'::text
    ]));
