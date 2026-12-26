-- مُولَّد من app/shared/db_schemas.py؛ لا تعدّله يدوياً.
-- مخطط لكل سياق محدد (01 §1). لا يقرأ سياق جداول سياق آخر.
CREATE SCHEMA IF NOT EXISTS "identity";  -- 1: Identity & Tenancy
CREATE SCHEMA IF NOT EXISTS "policy";  -- 2: Policy & Capability
CREATE SCHEMA IF NOT EXISTS "model_gateway";  -- 3: Model Gateway
CREATE SCHEMA IF NOT EXISTS "audit";  -- 4: Audit & Event Spine
CREATE SCHEMA IF NOT EXISTS "agents";  -- 5: Agent Registry & Skill Runtime
CREATE SCHEMA IF NOT EXISTS "engines";  -- 6: Engine Hub
CREATE SCHEMA IF NOT EXISTS "integration";  -- 7: Integration Hub
CREATE SCHEMA IF NOT EXISTS "channels";  -- 8: Channel Gateway
CREATE SCHEMA IF NOT EXISTS "organization";  -- 9: Organization Graph & Mandates
CREATE SCHEMA IF NOT EXISTS "framework";  -- 10: Framework Engine
CREATE SCHEMA IF NOT EXISTS "evidence";  -- 11: Evidence Ledger
CREATE SCHEMA IF NOT EXISTS "measurement";  -- 12: Measurement & ROI Ledger
CREATE SCHEMA IF NOT EXISTS "gap_engine";  -- 13: Readiness & Gap Engine
CREATE SCHEMA IF NOT EXISTS "studio";  -- 14: Agent Studio
CREATE SCHEMA IF NOT EXISTS "advisor";  -- 15: Advisor Runtime
CREATE SCHEMA IF NOT EXISTS "zero_bureaucracy";  -- 16: Zero-Bureaucracy Engine
CREATE SCHEMA IF NOT EXISTS "drafting";  -- 17: Drafting & Quality
CREATE SCHEMA IF NOT EXISTS "register";  -- 18: Register & Humanization
CREATE SCHEMA IF NOT EXISTS "reports";  -- 19: Signature Reports & Export
CREATE SCHEMA IF NOT EXISTS "commercial";  -- 20: Commercial & Licensing
CREATE SCHEMA IF NOT EXISTS "provisioning";  -- 21: Tenant Provisioning
CREATE SCHEMA IF NOT EXISTS "maturity";  -- 22: Maturity & Promotion
CREATE SCHEMA IF NOT EXISTS "cockpit";  -- 23: Executive Cockpit
CREATE SCHEMA IF NOT EXISTS "work";  -- 27: Work
