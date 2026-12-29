-- Alerts and cases. The rules that must never be broken live in the database, not in the application.
DROP SCHEMA IF EXISTS casework CASCADE;
CREATE SCHEMA casework;
SET search_path = casework;

CREATE TYPE case_status AS ENUM ('open', 'in_review', 'escalated', 'closed');
CREATE TYPE alert_source AS ENUM ('rules', 'model_graph');

CREATE TABLE cases (
  case_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  account     text NOT NULL UNIQUE,
  status      case_status NOT NULL DEFAULT 'open',
  priority    smallint NOT NULL CHECK (priority BETWEEN 1 AND 3),
  opened_at   timestamptz NOT NULL,
  closed_at   timestamptz,
  disposition text,
  CHECK ((status = 'closed') = (closed_at IS NOT NULL AND disposition IS NOT NULL)),
  CHECK (closed_at IS NULL OR closed_at >= opened_at)
);

CREATE TABLE alerts (
  alert_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  case_id     bigint NOT NULL REFERENCES cases,
  tx_id       bigint NOT NULL,
  source      alert_source NOT NULL,
  occurred_at timestamptz NOT NULL,
  src         text NOT NULL,
  dst         text NOT NULL,
  amount      numeric(20, 2) NOT NULL CHECK (amount > 0),
  currency    text NOT NULL,
  format      text NOT NULL,
  score       double precision NOT NULL,
  rules_fired text[] NOT NULL DEFAULT '{}',
  UNIQUE (tx_id, source)
);

-- Append-only trail of status changes.
CREATE TABLE case_events (
  event_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  case_id    bigint NOT NULL REFERENCES cases,
  old_status case_status NOT NULL,
  new_status case_status NOT NULL,
  changed_at timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION log_status_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status = 'closed' THEN
    RAISE EXCEPTION 'case % is closed', OLD.case_id USING ERRCODE = 'check_violation';
  END IF;
  INSERT INTO casework.case_events (case_id, old_status, new_status) VALUES (OLD.case_id, OLD.status, NEW.status);
  RETURN NEW;
END $$;

CREATE TRIGGER case_status_change BEFORE UPDATE OF status ON cases
  FOR EACH ROW EXECUTE FUNCTION log_status_change();

-- Every scored test transaction, for thresholds and look-back queries.
CREATE TABLE scored_transactions (
  tx_id       bigint PRIMARY KEY,
  occurred_at timestamptz NOT NULL,
  src         text NOT NULL,
  dst         text NOT NULL,
  amount      numeric(20, 2) NOT NULL,
  currency    text NOT NULL,
  format      text NOT NULL,
  score_rules double precision NOT NULL,
  score_model double precision NOT NULL
);
