-- Development-only PostgreSQL schema. Do not store PHI or patient information.
CREATE TABLE IF NOT EXISTS prospects (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  practice_name TEXT NOT NULL,
  email TEXT NOT NULL,
  website TEXT NOT NULL,
  source_url TEXT NOT NULL,
  contact_name TEXT NOT NULL,
  personalization TEXT NOT NULL,
  business_phone TEXT NOT NULL,
  county TEXT NOT NULL,
  approved BOOLEAN NOT NULL DEFAULT FALSE,
  suppressed BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT prospects_unique_email UNIQUE (email)
);
CREATE TABLE IF NOT EXISTS activity (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email TEXT NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('drafted','approved','sent','reply','unsubscribed','bounced','suppressed','demo','accepted')),
  detail TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS activity_email_idx ON activity(email);
CREATE TABLE IF NOT EXISTS suppressions (
  email TEXT PRIMARY KEY,
  reason TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
