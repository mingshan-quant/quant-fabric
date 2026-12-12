-- Main-owned fixed legacy-producer admission cut. No key or historical row changes.
BEGIN IMMEDIATE;
CREATE TRIGGER r55_local01_packages_new BEFORE INSERT ON packages
WHEN NEW.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_summaries_new BEFORE INSERT ON summaries
WHEN NEW.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_summary_documents_new BEFORE INSERT ON summary_v2_documents
WHEN NEW.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_summary_transports_new BEFORE INSERT ON summary_v2_transports
WHEN NEW.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_summary_heads_new BEFORE INSERT ON summary_v2_heads
WHEN NEW.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_results_new BEFORE INSERT ON research_results_v1
WHEN NEW.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_result_transports_new BEFORE INSERT ON research_result_transports_v1
WHEN NEW.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_pairing_new BEFORE INSERT ON pairing_slot
WHEN NEW.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_pairing_proof_new BEFORE UPDATE ON pairing_slot
WHEN OLD.producer IN ('local-01-qfthin','local-01')
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
CREATE TRIGGER r55_local01_registration_new BEFORE INSERT ON producers
WHEN NEW.producer IN ('local-01-qfthin','local-01')
 AND NOT EXISTS (SELECT 1 FROM producers WHERE producer=NEW.producer)
BEGIN SELECT RAISE(ABORT,'producer_new_writes_frozen'); END;
COMMIT;
