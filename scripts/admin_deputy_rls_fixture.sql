-- Isolated PostgreSQL fixture for the Admin/Deputy management RLS contract.
-- This schema is created only inside the GitHub Actions postgres service container.
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN BYPASSRLS;
CREATE SCHEMA auth;
CREATE SCHEMA private;

CREATE FUNCTION auth.uid()
RETURNS uuid
LANGUAGE sql STABLE
AS $$
  SELECT coalesce(
    nullif(current_setting('request.jwt.claim.sub', true), ''),
    nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'
  )::uuid;
$$;
GRANT USAGE ON SCHEMA auth, private, public TO authenticated, anon;
GRANT EXECUTE ON FUNCTION auth.uid() TO PUBLIC;

CREATE TABLE public.profiles (
  id uuid PRIMARY KEY,
  role text NOT NULL,
  is_active boolean NOT NULL DEFAULT true
);
CREATE TABLE public.trading_accounts (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL
);
CREATE TABLE public.orders (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL
);
CREATE TABLE public.balance_history (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL
);
CREATE TABLE public.financial_events (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL
);
CREATE TABLE public.order_events (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL
);
CREATE TABLE public.liquidation_events (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL
);

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trading_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.balance_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.financial_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.liquidation_events ENABLE ROW LEVEL SECURITY;

GRANT SELECT ON public.profiles, public.trading_accounts, public.orders,
  public.balance_history TO authenticated;

CREATE POLICY profiles_select_own ON public.profiles
  FOR SELECT TO authenticated USING (id = auth.uid());
CREATE POLICY trading_accounts_select_own ON public.trading_accounts
  FOR SELECT TO authenticated USING (user_id = auth.uid());
CREATE POLICY orders_select_own ON public.orders
  FOR SELECT TO authenticated USING (user_id = auth.uid());
CREATE POLICY balance_history_select_own ON public.balance_history
  FOR SELECT TO authenticated USING (user_id = auth.uid());

INSERT INTO public.profiles (id, role, is_active) VALUES
  ('00000000-0000-4000-8000-000000000001', 'admin', true),
  ('00000000-0000-4000-8000-000000000002', 'deputy', true),
  ('00000000-0000-4000-8000-000000000003', 'user', true);

INSERT INTO public.trading_accounts (id, user_id) VALUES
  ('10000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001'),
  ('10000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000002'),
  ('10000000-0000-4000-8000-000000000003', '00000000-0000-4000-8000-000000000003');

INSERT INTO public.orders (id, user_id) VALUES
  ('20000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001'),
  ('20000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000002'),
  ('20000000-0000-4000-8000-000000000003', '00000000-0000-4000-8000-000000000003');

INSERT INTO public.balance_history (id, user_id) VALUES
  ('30000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001'),
  ('30000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000002'),
  ('30000000-0000-4000-8000-000000000003', '00000000-0000-4000-8000-000000000003');

INSERT INTO public.financial_events (id, user_id) VALUES
  ('40000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001'),
  ('40000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000002'),
  ('40000000-0000-4000-8000-000000000003', '00000000-0000-4000-8000-000000000003');

INSERT INTO public.order_events (id, user_id) VALUES
  ('50000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001'),
  ('50000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000002'),
  ('50000000-0000-4000-8000-000000000003', '00000000-0000-4000-8000-000000000003');

INSERT INTO public.liquidation_events (id, user_id) VALUES
  ('60000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001'),
  ('60000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000002'),
  ('60000000-0000-4000-8000-000000000003', '00000000-0000-4000-8000-000000000003');
