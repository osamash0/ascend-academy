"""Restore five declared NOT NULL columns (20261203120100_restore_declared_not_null.sql).

Production lacks these NOT NULL declarations. The test recreates that drift on a
database built from the migrations, puts a NULL into quiz_questions.metadata the
way production holds 510 of them, re-runs the migration and checks that every
column is NOT NULL again and the NULL became {}.
"""
from __future__ import annotations

import pathlib
import uuid

import pytest

pytestmark = pytest.mark.db

MIGRATION = (
    pathlib.Path(__file__).resolve().parents[3]
    / "supabase" / "migrations" / "20261203120100_restore_declared_not_null.sql"
)
COLUMNS = [
    ("backend_cache", "created_at"),
    ("learning_events", "created_at"),
    ("notifications", "user_id"),
    ("quiz_questions", "metadata"),
    ("tutor_messages", "created_at"),
]


def _migration_body() -> str:
    """The migration without its own BEGIN/COMMIT, so a test can run it inside
    a transaction that is rolled back afterwards."""
    lines = MIGRATION.read_text().splitlines()
    return "\n".join(l for l in lines if l.strip() not in ("BEGIN;", "COMMIT;"))


def _in_primary_key(cur, table: str, column: str) -> bool:
    cur.execute(
        """
        SELECT EXISTS (
          SELECT 1 FROM pg_index i
          JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey)
          WHERE i.indrelid = %s::regclass AND i.indisprimary AND a.attname = %s)
        """,
        (f"public.{table}", column),
    )
    return cur.fetchone()[0]


def _nullable(cur, table: str, column: str) -> str | None:
    cur.execute(
        "SELECT is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s AND column_name = %s",
        (table, column),
    )
    row = cur.fetchone()
    return row[0] if row else None


def test_migration_restores_not_null_and_backfills_metadata(db_conn, make_user, make_course):
    owner = make_user(role="professor")
    course = make_course(owner)
    with db_conn.transaction(force_rollback=True), db_conn.cursor() as cur:
        present = [
            (t, c) for t, c in COLUMNS
            if _nullable(cur, t, c) is not None and not _in_primary_key(cur, t, c)
        ]
        assert ("quiz_questions", "metadata") in present

        # Recreate production's drift.
        for t, c in present:
            cur.execute(f'ALTER TABLE public."{t}" ALTER COLUMN "{c}" DROP NOT NULL')
        lecture = uuid.uuid4()
        cur.execute(
            "INSERT INTO public.lectures (id, title, professor_id, course_id) VALUES (%s, 'L', %s, %s)",
            (str(lecture), str(owner), str(course)),
        )
        cur.execute(
            "INSERT INTO public.slides (lecture_id, slide_number, title) VALUES (%s, 1, 'S') RETURNING id",
            (str(lecture),),
        )
        slide = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO public.quiz_questions (slide_id, question_text, options, correct_answer, metadata) "
            "VALUES (%s, 'Q?', '[\"a\",\"b\"]'::jsonb, 0, NULL) RETURNING id",
            (str(slide),),
        )
        qid = cur.fetchone()[0]

        cur.execute(_migration_body())

        for t, c in present:
            assert _nullable(cur, t, c) == "NO", f"{t}.{c} still nullable"
        cur.execute("SELECT metadata FROM public.quiz_questions WHERE id = %s", (qid,))
        assert cur.fetchone()[0] == {}


def test_migration_is_a_no_op_on_the_declared_schema(db_conn):
    with db_conn.transaction(force_rollback=True), db_conn.cursor() as cur:
        before = {(t, c): _nullable(cur, t, c) for t, c in COLUMNS}
        cur.execute(_migration_body())
        after = {(t, c): _nullable(cur, t, c) for t, c in COLUMNS}
    assert before == after
