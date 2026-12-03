-- upsert_course_visit records a visit for the caller only.
--
-- 20260606000001 created the function SECURITY DEFINER with a p_user_id
-- parameter and the comment "Only the authenticated user may call this for
-- themselves", but nothing checked it: any signed-in account could write or
-- increment course_visits rows for any other user id (found by the definer
-- audit on a database rebuilt from the migrations, 3 Dec 2026).
--
-- The signature stays, so the client call in src/services/studentService.ts
-- keeps working. The row is now always written for auth.uid(); a p_user_id
-- that names someone else is rejected. No backend code calls this function.
--
-- Prod's migration ledger is unreliable: apply by hand
-- (docs/runbooks/apply-a-migration-by-hand.md), verify in pg_catalog.

CREATE OR REPLACE FUNCTION public.upsert_course_visit(
    p_user_id   UUID,
    p_course_id UUID
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'upsert_course_visit requires a signed-in caller'
            USING ERRCODE = '42501';
    END IF;
    IF p_user_id IS DISTINCT FROM auth.uid() THEN
        RAISE EXCEPTION 'upsert_course_visit records visits only for the caller'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO public.course_visits (user_id, course_id, last_visited_at, visit_count)
    VALUES (auth.uid(), p_course_id, now(), 1)
    ON CONFLICT (user_id, course_id)
    DO UPDATE SET
        last_visited_at = now(),
        visit_count     = course_visits.visit_count + 1;
END;
$$;

-- Same ACL as 20261011000000; restated for the definer lint.
REVOKE ALL ON FUNCTION public.upsert_course_visit(UUID, UUID) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.upsert_course_visit(UUID, UUID) TO authenticated;
