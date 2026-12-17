-- ============================================================================
-- HoneyChain-AE Prototype Database Schema & Row-Level Security (RLS) Snapshot
-- Exported from live Supabase PostgreSQL instance for submission release v1.0.0
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Custom role enum used by public.profiles
DO $$
BEGIN
  CREATE TYPE public.user_role AS ENUM (
    'beekeeper',
    'fpo',
    'buyer',
    'government',
    'consumer'
  );
EXCEPTION
  WHEN duplicate_object THEN NULL;
END $$;

-- ============================================================================
-- 1. CORE IDENTITY & EVIDENCE TABLES (RLS ENABLED)
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.profiles (
  id uuid PRIMARY KEY REFERENCES auth.users(id),
  full_name text,
  role public.user_role NOT NULL DEFAULT 'consumer'::public.user_role,
  organization text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.hive_evidence (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  apiary_id text NOT NULL,
  beekeeper_id uuid REFERENCES public.profiles(id),
  temperature_c numeric,
  humidity_pct numeric,
  acoustic_risk_score numeric,
  sensor_ok boolean NOT NULL DEFAULT true,
  recorded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.harvest_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  apiary_id text NOT NULL,
  container_id text NOT NULL,
  measured_mass_kg numeric NOT NULL,
  operator_id uuid REFERENCES public.profiles(id),
  fpo_collector_id uuid REFERENCES public.profiles(id),
  recorded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.claims (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  harvest_event_id uuid REFERENCES public.harvest_events(id),
  claim_type text NOT NULL,
  status text NOT NULL DEFAULT 'pending'::text,
  evidence_summary text,
  reviewed_by uuid REFERENCES public.profiles(id),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ============================================================================
-- 2. ACTIVE WORKFLOW TABLES (NEXT.JS PROTOTYPE DASHBOARDS)
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.honey_lots (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  beekeeper_id uuid REFERENCES auth.users(id),
  apiary_id text NOT NULL,
  quantity_kg double precision NOT NULL,
  ai_evidence_id uuid REFERENCES public.hive_evidence(id),
  status text DEFAULT 'logged'::text,
  created_at timestamptz DEFAULT now(),
  ai_status text DEFAULT 'Normal'::text,
  ai_confidence text DEFAULT 'N/A'::text,
  price_per_kg double precision DEFAULT 0,
  final_payout double precision DEFAULT 0,
  buyer_company text,
  receipt_id text,
  archived boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS public.buyer_demands (
  company_name text PRIMARY KEY,
  requested_quantity_kg double precision NOT NULL,
  offered_price_per_kg double precision NOT NULL,
  updated_at timestamptz DEFAULT now(),
  contact_email text
);

CREATE TABLE IF NOT EXISTS public.retail_bottles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_name text NOT NULL,
  product_name text NOT NULL,
  description text,
  price_per_bottle double precision NOT NULL,
  stock_quantity integer NOT NULL,
  parent_receipt_id text NOT NULL,
  rating double precision DEFAULT 5.0,
  review_count integer DEFAULT 0,
  created_at timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.consumer_transactions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  bottle_id uuid REFERENCES public.retail_bottles(id),
  consumer_email text,
  quantity integer NOT NULL,
  total_paid double precision NOT NULL,
  purchase_date timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.product_reviews (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  bottle_id uuid REFERENCES public.retail_bottles(id),
  consumer_email text NOT NULL,
  rating integer NOT NULL,
  UNIQUE (bottle_id, consumer_email)
);

-- ============================================================================
-- 3. AUXILIARY NORMALIZED LEDGER TABLES PRESENT IN PROTOTYPE SCHEMA
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.government_authorizations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  lot_id uuid REFERENCES public.honey_lots(id),
  authorized_by uuid REFERENCES auth.users(id),
  notes text,
  authorized_at timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.consumer_bottles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  qr_hash text NOT NULL UNIQUE,
  buyer_processor_id uuid REFERENCES auth.users(id),
  parent_lot_id uuid REFERENCES public.honey_lots(id),
  bottled_date timestamptz DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.transactions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid REFERENCES auth.users(id),
  buyer_id uuid REFERENCES auth.users(id),
  lot_id uuid REFERENCES public.honey_lots(id),
  price_paid double precision NOT NULL,
  transaction_date timestamptz DEFAULT now()
);

-- ============================================================================
-- 4. ROW-LEVEL SECURITY (RLS) CONFIGURATION & POLICIES (AS DEPLOYED)
-- ============================================================================

-- Tables with RLS enabled in deployed prototype
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hive_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.harvest_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claims ENABLE ROW LEVEL SECURITY;

-- Tables with RLS disabled in deployed prototype to support open prototype
-- testing and login-free public QR verification (/verify?receipt=...).
-- Production deployment requires role-scoped RLS policies on these tables.
ALTER TABLE public.honey_lots DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.buyer_demands DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.retail_bottles DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.consumer_transactions DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.product_reviews DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.government_authorizations DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.consumer_bottles DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.transactions DISABLE ROW LEVEL SECURITY;

-- Active RLS Policies (from pg_policies)
CREATE POLICY "Users can read their own profile"
  ON public.profiles
  AS PERMISSIVE
  FOR SELECT
  TO public
  USING (auth.uid() = id);

CREATE POLICY "Users can update their own profile"
  ON public.profiles
  AS PERMISSIVE
  FOR UPDATE
  TO public
  USING (auth.uid() = id);

CREATE POLICY "Beekeepers manage their own hive evidence"
  ON public.hive_evidence
  AS PERMISSIVE
  FOR INSERT
  TO public
  WITH CHECK (auth.uid() = beekeeper_id);

CREATE POLICY "Signed-in users can read hive evidence"
  ON public.hive_evidence
  AS PERMISSIVE
  FOR SELECT
  TO public
  USING (auth.role() = 'authenticated'::text);

CREATE POLICY "Signed-in users can read harvest events"
  ON public.harvest_events
  AS PERMISSIVE
  FOR SELECT
  TO public
  USING (auth.role() = 'authenticated'::text);

CREATE POLICY "Signed-in users can read claims"
  ON public.claims
  AS PERMISSIVE
  FOR SELECT
  TO public
  USING (auth.role() = 'authenticated'::text);
