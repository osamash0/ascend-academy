-- Restore five NOT NULL declarations that production lacks.
--
-- The migrations declare these columns NOT NULL, but a read-only catalogue
-- comparison of production with a database rebuilt from the migrations
-- (23 Nov 2026) found them nullable there:
--   backend_cache.created_at, learning_events.created_at,
--   notifications.user_id, quiz_questions.metadata, tutor_messages.created_at.
-- Only quiz_questions.metadata held NULLs (510 of 1,204 rows, created
-- 2 Mar to 15 Jun 2026); the readers already treat NULL as {} (exam_service,
-- review/card_factory, concept_graph, localization_service, lectureService).
--
-- On a database built from the migrations every statement below is a no-op.
-- Each step is guarded, so the file is safe on both shapes of the schema
-- (production's learning_events is not partitioned, and its tutor_messages
-- has a different shape). A column that still holds NULLs after the backfill
-- makes the ALTER fail and the whole transaction roll back: check first with
--   SELECT count(*) FROM <table> WHERE <column> IS NULL;
--
-- Prod's migration ledger is unreliable: apply by hand
-- (docs/runbooks/apply-a-migration-by-hand.md), verify in pg_catalog:
--   SELECT table_name, column_name, is_nullable FROM information_schema.columns
--   WHERE table_schema = 'public' AND (table_name, column_name) IN (...);

BEGIN;

-- quiz_questions.metadata: backfill, default, NOT NULL.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns
             WHERE table_schema = 'public' AND table_name = 'quiz_questions'
               AND column_name = 'metadata') THEN
    UPDATE public.quiz_questions SET metadata = '{}'::jsonb WHERE metadata IS NULL;
    ALTER TABLE public.quiz_questions ALTER COLUMN metadata SET DEFAULT '{}'::jsonb;
    ALTER TABLE public.quiz_questions ALTER COLUMN metadata SET NOT NULL;
  END IF;
END
$$;

-- The other four held no NULLs when checked; only the constraint is restored.
DO $$
DECLARE
  _t text;
  _c text;
BEGIN
  FOR _t, _c IN VALUES
      ('backend_cache',   'created_at'),
      ('learning_events', 'created_at'),
      ('notifications',   'user_id'),
      ('tutor_messages',  'created_at')
  LOOP
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = 'public' AND table_name = _t
                 AND column_name = _c AND is_nullable = 'YES') THEN
      EXECUTE format('ALTER TABLE public.%I ALTER COLUMN %I SET NOT NULL', _t, _c);
    END IF;
  END LOOP;
END
$$;

COMMIT;
