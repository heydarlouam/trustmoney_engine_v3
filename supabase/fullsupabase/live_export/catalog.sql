-- Live catalog definitions; generated from pg_catalog.

-- CONSTRAINTS
ALTER TABLE "public"."balance_history" ADD CONSTRAINT "balance_history_account_id_user_id_fkey" FOREIGN KEY (account_id, user_id) REFERENCES trading_accounts(id, user_id);
ALTER TABLE "public"."balance_history" ADD CONSTRAINT "balance_history_changed_by_fkey" FOREIGN KEY (changed_by) REFERENCES profiles(id);
ALTER TABLE "public"."balance_history" ADD CONSTRAINT "balance_history_check" CHECK (old_balance <> new_balance);
ALTER TABLE "public"."balance_history" ADD CONSTRAINT "balance_history_order_id_fkey" FOREIGN KEY (order_id) REFERENCES orders(id);
ALTER TABLE "public"."balance_history" ADD CONSTRAINT "balance_history_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."balance_history" ADD CONSTRAINT "balance_history_request_id_key" UNIQUE (request_id);
ALTER TABLE "public"."balance_history" ADD CONSTRAINT "balance_history_user_id_fkey" FOREIGN KEY (user_id) REFERENCES profiles(id);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_attempts_check" CHECK (attempts >= 0);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_check" CHECK (status <> 'processing'::text OR worker_id IS NOT NULL AND locked_at IS NOT NULL AND lease_expires_at IS NOT NULL);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_check1" CHECK (status = 'completed'::text AND completed_at IS NOT NULL OR status <> 'completed'::text AND completed_at IS NULL);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_event_type_check" CHECK (event_type = ANY (ARRAY['deposit_approval'::text, 'deposit_rejection'::text, 'withdrawal_request'::text, 'withdrawal_approval'::text, 'withdrawal_rejection'::text, 'balance_adjustment'::text]));
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_max_attempts_check" CHECK (max_attempts > 0);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_payload_check" CHECK (jsonb_typeof(payload) = 'object'::text);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_request_id_key" UNIQUE (request_id);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_requested_by_fkey" FOREIGN KEY (requested_by) REFERENCES profiles(id) ON DELETE RESTRICT;
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_result_check" CHECK (jsonb_typeof(result) = 'object'::text);
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_status_check" CHECK (status = ANY (ARRAY['pending'::text, 'processing'::text, 'completed'::text, 'failed'::text]));
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_transaction_id_fkey" FOREIGN KEY (transaction_id) REFERENCES transactions(id) ON DELETE RESTRICT;
ALTER TABLE "public"."financial_events" ADD CONSTRAINT "financial_events_user_id_fkey" FOREIGN KEY (user_id) REFERENCES profiles(id) ON DELETE RESTRICT;
ALTER TABLE "public"."instruments" ADD CONSTRAINT "instruments_check" CHECK (min_size > 0::numeric AND max_size >= min_size AND step_size > 0::numeric AND contract_size > 0::numeric);
ALTER TABLE "public"."instruments" ADD CONSTRAINT "instruments_kind_check" CHECK (kind = ANY (ARRAY['crypto'::text, 'metal'::text, 'oil'::text, 'index'::text]));
ALTER TABLE "public"."instruments" ADD CONSTRAINT "instruments_pkey" PRIMARY KEY (symbol);
ALTER TABLE "public"."instruments" ADD CONSTRAINT "instruments_price_precision_check" CHECK (price_precision >= 0 AND price_precision <= 10);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_account_id_user_id_fkey" FOREIGN KEY (account_id, user_id) REFERENCES trading_accounts(id, user_id) ON DELETE RESTRICT;
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_attempts_check" CHECK (attempts >= 0);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_check" CHECK (status <> 'processing'::text OR worker_id IS NOT NULL AND locked_at IS NOT NULL AND lease_expires_at IS NOT NULL);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_check1" CHECK (status = 'completed'::text AND completed_at IS NOT NULL OR status <> 'completed'::text AND completed_at IS NULL);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_max_attempts_check" CHECK (max_attempts > 0);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_payload_check" CHECK (jsonb_typeof(payload) = 'object'::text);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_request_id_key" UNIQUE (request_id);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_result_check" CHECK (jsonb_typeof(result) = 'object'::text);
ALTER TABLE "public"."liquidation_events" ADD CONSTRAINT "liquidation_events_status_check" CHECK (status = 'completed'::text);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_attempts_check" CHECK (attempts >= 0);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_check" CHECK (status <> 'processing'::text OR worker_id IS NOT NULL AND locked_at IS NOT NULL AND lease_expires_at IS NOT NULL);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_check1" CHECK (status = 'completed'::text AND completed_at IS NOT NULL OR status <> 'completed'::text AND completed_at IS NULL);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_check2" CHECK ((event_type <> ALL (ARRAY['modify_order'::text, 'cancel_order'::text, 'close_order'::text])) OR order_id IS NOT NULL);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_event_type_check" CHECK (event_type = ANY (ARRAY['place_order'::text, 'modify_order'::text, 'cancel_order'::text, 'close_order'::text, 'pending_fill'::text, 'reject_pending_order'::text]));
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_max_attempts_check" CHECK (max_attempts > 0);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_order_id_fkey" FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE RESTRICT;
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_payload_check" CHECK (jsonb_typeof(payload) = 'object'::text);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_request_id_key" UNIQUE (request_id);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_result_check" CHECK (jsonb_typeof(result) = 'object'::text);
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_status_check" CHECK (status = ANY (ARRAY['pending'::text, 'completed'::text, 'rejected'::text]));
ALTER TABLE "public"."order_events" ADD CONSTRAINT "order_events_user_id_fkey" FOREIGN KEY (user_id) REFERENCES profiles(id) ON DELETE RESTRICT;
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_account_owner_fk" FOREIGN KEY (account_id, user_id) REFERENCES trading_accounts(id, user_id) ON DELETE RESTRICT;
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_check" CHECK ((pending_price IS NULL OR pending_price > 0::numeric) AND (entry_price IS NULL OR entry_price > 0::numeric) AND (exit_price IS NULL OR exit_price > 0::numeric) AND (take_profit IS NULL OR take_profit > 0::numeric) AND (stop_loss IS NULL OR stop_loss > 0::numeric));
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_close_reason_check" CHECK (close_reason IS NULL OR (close_reason = ANY (ARRAY['manual'::text, 'take_profit'::text, 'stop_loss'::text, 'liquidation'::text])));
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_commission_check" CHECK (commission >= 0::numeric);
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_leverage_check" CHECK (leverage > 0);
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_margin_check" CHECK (margin >= 0::numeric);
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_order_type_check" CHECK (order_type = ANY (ARRAY['market'::text, 'limit'::text, 'stop'::text]));
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_side_check" CHECK (side = ANY (ARRAY['buy'::text, 'sell'::text]));
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_size_check" CHECK (size > 0::numeric);
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_status_check" CHECK (status = ANY (ARRAY['pending'::text, 'open'::text, 'closed'::text, 'cancelled'::text, 'rejected'::text]));
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_symbol_fkey" FOREIGN KEY (symbol) REFERENCES instruments(symbol);
ALTER TABLE "public"."orders" ADD CONSTRAINT "orders_version_check" CHECK (version > 0);
ALTER TABLE "public"."profiles" ADD CONSTRAINT "profiles_id_fkey" FOREIGN KEY (id) REFERENCES auth.users(id) ON DELETE CASCADE;
ALTER TABLE "public"."profiles" ADD CONSTRAINT "profiles_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."profiles" ADD CONSTRAINT "profiles_role_check" CHECK (role = ANY (ARRAY['user'::text, 'deputy'::text, 'admin'::text]));
ALTER TABLE "public"."trading_accounts" ADD CONSTRAINT "trading_accounts_account_version_check" CHECK (account_version > 0);
ALTER TABLE "public"."trading_accounts" ADD CONSTRAINT "trading_accounts_check" CHECK (used_margin >= 0::numeric AND pending_margin >= 0::numeric);
ALTER TABLE "public"."trading_accounts" ADD CONSTRAINT "trading_accounts_id_user_id_key" UNIQUE (id, user_id);
ALTER TABLE "public"."trading_accounts" ADD CONSTRAINT "trading_accounts_leverage_check" CHECK (leverage > 0);
ALTER TABLE "public"."trading_accounts" ADD CONSTRAINT "trading_accounts_liquidation_status_check" CHECK (liquidation_status = ANY (ARRAY['active'::text, 'liquidating'::text, 'liquidated'::text]));
ALTER TABLE "public"."trading_accounts" ADD CONSTRAINT "trading_accounts_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."trading_accounts" ADD CONSTRAINT "trading_accounts_user_id_fkey" FOREIGN KEY (user_id) REFERENCES profiles(id) ON DELETE RESTRICT;
ALTER TABLE "public"."trading_accounts" ADD CONSTRAINT "trading_accounts_user_id_key" UNIQUE (user_id);
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_amount_check" CHECK (amount > 0::numeric);
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_balance_request_id_key" UNIQUE (balance_request_id);
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_currency_check" CHECK (currency = 'USDT'::text);
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_network_check" CHECK (network = ANY (ARRAY['TRC20'::text, 'BEP20'::text]));
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_review_consistency" CHECK (type = 'deposit'::text AND (status = 'pending'::text AND reviewed_by IS NULL AND reviewed_at IS NULL AND applied_at IS NULL AND refunded_at IS NULL OR status = 'rejected'::text AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND applied_at IS NULL AND refunded_at IS NULL OR status = 'completed'::text AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND applied_at IS NOT NULL AND refunded_at IS NULL) OR type = 'withdraw'::text AND (status = 'pending'::text AND reviewed_by IS NULL AND reviewed_at IS NULL AND refunded_at IS NULL OR status = 'completed'::text AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND applied_at IS NOT NULL AND refunded_at IS NULL OR status = 'rejected'::text AND (reviewed_by IS NULL AND reviewed_at IS NULL AND applied_at IS NULL AND refunded_at IS NULL OR reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND applied_at IS NOT NULL AND refunded_at IS NOT NULL)));
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_reviewed_by_fkey" FOREIGN KEY (reviewed_by) REFERENCES profiles(id);
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_status_check" CHECK (status = ANY (ARRAY['pending'::text, 'completed'::text, 'rejected'::text]));
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_type_check" CHECK (type = ANY (ARRAY['deposit'::text, 'withdraw'::text]));
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_user_id_fkey" FOREIGN KEY (user_id) REFERENCES profiles(id);
ALTER TABLE "public"."transactions" ADD CONSTRAINT "transactions_wallet_id_fkey" FOREIGN KEY (wallet_id) REFERENCES wallets(id) ON DELETE RESTRICT;
ALTER TABLE "public"."wallets" ADD CONSTRAINT "wallets_currency_check" CHECK (currency = 'USDT'::text);
ALTER TABLE "public"."wallets" ADD CONSTRAINT "wallets_display_order_check" CHECK (display_order >= 0);
ALTER TABLE "public"."wallets" ADD CONSTRAINT "wallets_name_check" CHECK (length(TRIM(BOTH FROM name)) > 0);
ALTER TABLE "public"."wallets" ADD CONSTRAINT "wallets_network_check" CHECK (network = ANY (ARRAY['TRC20'::text, 'BEP20'::text]));
ALTER TABLE "public"."wallets" ADD CONSTRAINT "wallets_network_wallet_address_key" UNIQUE (network, wallet_address);
ALTER TABLE "public"."wallets" ADD CONSTRAINT "wallets_pkey" PRIMARY KEY (id);
ALTER TABLE "public"."wallets" ADD CONSTRAINT "wallets_wallet_address_check" CHECK (length(TRIM(BOTH FROM wallet_address)) > 0);

-- INDEXES
CREATE INDEX balance_history_account_changed_idx ON public.balance_history USING btree (account_id, changed_at DESC);
CREATE INDEX balance_history_account_user_fk_idx ON public.balance_history USING btree (account_id, user_id);
CREATE INDEX balance_history_changed_by_fk_idx ON public.balance_history USING btree (changed_by);
CREATE INDEX balance_history_order_fk_idx ON public.balance_history USING btree (order_id);
CREATE UNIQUE INDEX balance_history_pkey ON public.balance_history USING btree (id);
CREATE UNIQUE INDEX balance_history_request_id_key ON public.balance_history USING btree (request_id);
CREATE INDEX balance_history_user_changed_idx ON public.balance_history USING btree (user_id, changed_at DESC);
CREATE INDEX financial_events_lease_idx ON public.financial_events USING btree (lease_expires_at) WHERE (status = 'processing'::text);
CREATE UNIQUE INDEX financial_events_one_admin_decision_per_transaction ON public.financial_events USING btree (transaction_id) WHERE ((transaction_id IS NOT NULL) AND (event_type = ANY (ARRAY['deposit_approval'::text, 'deposit_rejection'::text, 'withdrawal_approval'::text, 'withdrawal_rejection'::text])));
CREATE UNIQUE INDEX financial_events_one_unfinished_per_transaction ON public.financial_events USING btree (transaction_id) WHERE ((transaction_id IS NOT NULL) AND (status = ANY (ARRAY['pending'::text, 'processing'::text, 'failed'::text])));
CREATE INDEX financial_events_pending_idx ON public.financial_events USING btree (next_attempt_at, created_at) WHERE (status = 'pending'::text);
CREATE UNIQUE INDEX financial_events_pkey ON public.financial_events USING btree (id);
CREATE UNIQUE INDEX financial_events_request_id_key ON public.financial_events USING btree (request_id);
CREATE INDEX financial_events_requested_by_fk_idx ON public.financial_events USING btree (requested_by);
CREATE INDEX financial_events_transaction_fk_idx ON public.financial_events USING btree (transaction_id);
CREATE INDEX financial_events_transaction_idx ON public.financial_events USING btree (transaction_id) WHERE (transaction_id IS NOT NULL);
CREATE INDEX financial_events_user_created_idx ON public.financial_events USING btree (user_id, created_at DESC);
CREATE UNIQUE INDEX instruments_pkey ON public.instruments USING btree (symbol);
CREATE INDEX liquidation_events_account_user_fk_idx ON public.liquidation_events USING btree (account_id, user_id);
CREATE UNIQUE INDEX liquidation_events_one_active_per_account ON public.liquidation_events USING btree (account_id) WHERE (status = ANY (ARRAY['pending'::text, 'processing'::text]));
CREATE UNIQUE INDEX liquidation_events_pkey ON public.liquidation_events USING btree (id);
CREATE UNIQUE INDEX liquidation_events_request_id_key ON public.liquidation_events USING btree (request_id);
CREATE UNIQUE INDEX order_events_client_request_uidx ON public.order_events USING btree (user_id, ((payload ->> 'client_request_id'::text))) WHERE ((event_type = 'place_order'::text) AND (payload ? 'client_request_id'::text));
CREATE UNIQUE INDEX order_events_one_active_mutation_per_order ON public.order_events USING btree (order_id) WHERE ((event_type = ANY (ARRAY['modify_order'::text, 'cancel_order'::text, 'close_order'::text])) AND (status = ANY (ARRAY['pending'::text, 'processing'::text])));
CREATE UNIQUE INDEX order_events_one_active_terminal_per_order ON public.order_events USING btree (order_id) WHERE ((event_type = ANY (ARRAY['cancel_order'::text, 'close_order'::text])) AND (status = ANY (ARRAY['pending'::text, 'processing'::text])));
CREATE INDEX order_events_order_idx ON public.order_events USING btree (order_id) WHERE (order_id IS NOT NULL);
CREATE INDEX order_events_pending_place_order_user_idx ON public.order_events USING btree (user_id, created_at) WHERE ((event_type = 'place_order'::text) AND (status = 'pending'::text));
CREATE UNIQUE INDEX order_events_pkey ON public.order_events USING btree (id);
CREATE UNIQUE INDEX order_events_request_id_key ON public.order_events USING btree (request_id);
CREATE INDEX order_events_user_created_idx ON public.order_events USING btree (user_id, created_at DESC);
CREATE INDEX orders_account_created_idx ON public.orders USING btree (account_id, created_at DESC);
CREATE INDEX orders_account_status_idx ON public.orders USING btree (account_id, status);
CREATE INDEX orders_account_user_fk_idx ON public.orders USING btree (account_id, user_id);
CREATE UNIQUE INDEX orders_client_request_uidx ON public.orders USING btree (user_id, client_request_id) WHERE (client_request_id IS NOT NULL);
CREATE UNIQUE INDEX orders_execution_request_uidx ON public.orders USING btree (execution_request_id) WHERE (execution_request_id IS NOT NULL);
CREATE UNIQUE INDEX orders_pkey ON public.orders USING btree (id);
CREATE INDEX orders_symbol_status_idx ON public.orders USING btree (symbol, status);
CREATE INDEX orders_user_status_idx ON public.orders USING btree (user_id, status);
CREATE UNIQUE INDEX profiles_pkey ON public.profiles USING btree (id);
CREATE UNIQUE INDEX trading_accounts_id_user_id_key ON public.trading_accounts USING btree (id, user_id);
CREATE UNIQUE INDEX trading_accounts_pkey ON public.trading_accounts USING btree (id);
CREATE UNIQUE INDEX trading_accounts_user_id_key ON public.trading_accounts USING btree (user_id);
CREATE UNIQUE INDEX transactions_balance_request_id_key ON public.transactions USING btree (balance_request_id);
CREATE UNIQUE INDEX transactions_network_hash_unique ON public.transactions USING btree (network, transaction_hash) WHERE ((type = 'deposit'::text) AND (transaction_hash IS NOT NULL));
CREATE UNIQUE INDEX transactions_pkey ON public.transactions USING btree (id);
CREATE INDEX transactions_reviewed_by_fk_idx ON public.transactions USING btree (reviewed_by);
CREATE INDEX transactions_status_created_idx ON public.transactions USING btree (status, created_at DESC);
CREATE INDEX transactions_type_idx ON public.transactions USING btree (type);
CREATE INDEX transactions_user_created_idx ON public.transactions USING btree (user_id, created_at DESC);
CREATE INDEX transactions_wallet_fk_idx ON public.transactions USING btree (wallet_id);
CREATE UNIQUE INDEX wallets_network_wallet_address_key ON public.wallets USING btree (network, wallet_address);
CREATE UNIQUE INDEX wallets_pkey ON public.wallets USING btree (id);

-- ROW LEVEL SECURITY POLICIES
CREATE POLICY "balance_history_select_management" ON "public"."balance_history" AS PERMISSIVE FOR SELECT TO "authenticated" USING (private.is_active_management_viewer_v1());
CREATE POLICY "balance_history_select_own" ON "public"."balance_history" AS PERMISSIVE FOR SELECT TO "authenticated" USING ((user_id = ( SELECT auth.uid() AS uid)));
CREATE POLICY "financial_events_select_management" ON "public"."financial_events" AS PERMISSIVE FOR SELECT TO "authenticated" USING (private.is_active_management_viewer_v1());
CREATE POLICY "instruments_read_authenticated" ON "public"."instruments" AS PERMISSIVE FOR SELECT TO "authenticated" USING (true);
CREATE POLICY "liquidation_events_select_management" ON "public"."liquidation_events" AS PERMISSIVE FOR SELECT TO "authenticated" USING (private.is_active_management_viewer_v1());
CREATE POLICY "order_events_select_management" ON "public"."order_events" AS PERMISSIVE FOR SELECT TO "authenticated" USING (private.is_active_management_viewer_v1());
CREATE POLICY "orders_select_management" ON "public"."orders" AS PERMISSIVE FOR SELECT TO "authenticated" USING (private.is_active_management_viewer_v1());
CREATE POLICY "orders_select_own" ON "public"."orders" AS PERMISSIVE FOR SELECT TO "authenticated" USING ((user_id = ( SELECT auth.uid() AS uid)));
CREATE POLICY "profiles_select_management" ON "public"."profiles" AS PERMISSIVE FOR SELECT TO "authenticated" USING (private.is_active_management_viewer_v1());
CREATE POLICY "profiles_select_own" ON "public"."profiles" AS PERMISSIVE FOR SELECT TO "authenticated" USING ((id = ( SELECT auth.uid() AS uid)));
CREATE POLICY "trading_accounts_select_management" ON "public"."trading_accounts" AS PERMISSIVE FOR SELECT TO "authenticated" USING (private.is_active_management_viewer_v1());
CREATE POLICY "trading_accounts_select_own" ON "public"."trading_accounts" AS PERMISSIVE FOR SELECT TO "authenticated" USING ((user_id = ( SELECT auth.uid() AS uid)));
CREATE POLICY "transactions_select_own_or_admin" ON "public"."transactions" AS PERMISSIVE FOR SELECT TO "authenticated" USING (((user_id = ( SELECT auth.uid() AS uid)) OR (EXISTS ( SELECT 1
   FROM profiles p
  WHERE ((p.id = ( SELECT auth.uid() AS uid)) AND (p.is_active = true) AND (p.role = ANY (ARRAY['admin'::text, 'deputy'::text])))))));
CREATE POLICY "wallets_select_active" ON "public"."wallets" AS PERMISSIVE FOR SELECT TO "authenticated" USING ((is_active = true));

-- NON-INTERNAL TRIGGERS
-- auth.users
CREATE TRIGGER on_auth_user_created_v2 AFTER INSERT ON auth.users FOR EACH ROW EXECUTE FUNCTION handle_new_user_v2();
-- auth.users
CREATE TRIGGER sync_profile_email_v2 AFTER UPDATE OF email ON auth.users FOR EACH ROW WHEN (old.email::text IS DISTINCT FROM new.email::text) EXECUTE FUNCTION sync_profile_email_v2();
-- public.balance_history
CREATE TRIGGER balance_history_updated_at BEFORE UPDATE ON balance_history FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.financial_events
CREATE TRIGGER financial_events_updated_at BEFORE UPDATE ON financial_events FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.instruments
CREATE TRIGGER instruments_updated_at BEFORE UPDATE ON instruments FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.liquidation_events
CREATE TRIGGER liquidation_events_updated_at BEFORE UPDATE ON liquidation_events FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.order_events
CREATE TRIGGER order_events_updated_at BEFORE UPDATE ON order_events FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.orders
CREATE TRIGGER orders_updated_at BEFORE UPDATE ON orders FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.orders
CREATE TRIGGER orders_validate_local_first_transition BEFORE INSERT OR UPDATE ON orders FOR EACH ROW EXECUTE FUNCTION validate_local_first_order_transition_v1();
-- public.profiles
CREATE TRIGGER profiles_updated_at BEFORE UPDATE ON profiles FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.trading_accounts
CREATE TRIGGER trading_accounts_updated_at BEFORE UPDATE ON trading_accounts FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.transactions
CREATE TRIGGER transactions_updated_at BEFORE UPDATE ON transactions FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- public.wallets
CREATE TRIGGER wallets_updated_at BEFORE UPDATE ON wallets FOR EACH ROW EXECUTE FUNCTION set_updated_at();
-- realtime.subscription
CREATE TRIGGER tr_check_filters BEFORE INSERT OR UPDATE ON realtime.subscription FOR EACH ROW EXECUTE FUNCTION realtime.subscription_check_filters();
-- storage.buckets
CREATE TRIGGER enforce_bucket_name_length_trigger BEFORE INSERT OR UPDATE OF name ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.enforce_bucket_name_length();
-- storage.buckets
CREATE TRIGGER enforce_versioning_status_transition BEFORE UPDATE OF versioning_status ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.enforce_versioning_status_transition();
-- storage.buckets
CREATE TRIGGER protect_active_lifecycle_states BEFORE DELETE ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.protect_active_lifecycle_states();
-- storage.buckets
CREATE TRIGGER protect_bucket_control_insert BEFORE INSERT ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.protect_bucket_control_columns('service_role');
-- storage.buckets
CREATE TRIGGER protect_bucket_control_update BEFORE UPDATE OF lifecycle_configuration, lifecycle_configuration_generation ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.protect_bucket_control_columns();
-- storage.buckets
CREATE TRIGGER protect_bucket_control_update_role AFTER UPDATE OF lifecycle_configuration, lifecycle_configuration_generation ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.enforce_bucket_lifecycle_service_role('service_role');
-- storage.buckets
CREATE TRIGGER protect_buckets_delete BEFORE DELETE ON storage.buckets FOR EACH STATEMENT EXECUTE FUNCTION storage.protect_delete();
-- storage.buckets
CREATE TRIGGER wake_lifecycle_on_policy_write AFTER INSERT OR UPDATE OF lifecycle_configuration_generation ON storage.buckets FOR EACH ROW EXECUTE FUNCTION storage.wake_lifecycle_state();
-- storage.buckets
CREATE TRIGGER wake_lifecycle_on_versioning_enable AFTER UPDATE OF versioning_status ON storage.buckets FOR EACH ROW WHEN (new.lifecycle_configuration IS NOT NULL) EXECUTE FUNCTION storage.wake_lifecycle_state();
-- storage.objects
CREATE TRIGGER protect_objects_delete BEFORE DELETE ON storage.objects FOR EACH STATEMENT EXECUTE FUNCTION storage.protect_delete();
-- storage.objects
CREATE TRIGGER update_objects_updated_at BEFORE UPDATE ON storage.objects FOR EACH ROW EXECUTE FUNCTION storage.update_updated_at_column();
