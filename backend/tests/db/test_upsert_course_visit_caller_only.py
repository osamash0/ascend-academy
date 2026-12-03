"""upsert_course_visit records a visit for the caller only
(20261203120000_upsert_course_visit_caller_only.sql).

Before the fix, any signed-in account could pass another user's id and write or
increment that user's course_visits row through the SECURITY DEFINER function.
"""
from __future__ import annotations

import uuid

import psycopg
import pytest

pytestmark = pytest.mark.db


def _as_user(cur, uid: uuid.UUID) -> None:
    cur.execute("SET ROLE authenticated")
    cur.execute("SELECT set_config('request.jwt.claim.sub', %s, false)", (str(uid),))
    cur.execute("SELECT set_config('request.jwt.claim.role', %s, false)", ("authenticated",))


def _reset_user(cur) -> None:
    cur.execute("RESET ROLE")
    cur.execute("SELECT set_config('request.jwt.claim.sub', '', false)")
    cur.execute("SELECT set_config('request.jwt.claim.role', '', false)")


def _visits(cur, user_id: uuid.UUID, course_id: uuid.UUID):
    cur.execute(
        "SELECT visit_count FROM public.course_visits WHERE user_id = %s AND course_id = %s",
        (str(user_id), str(course_id)),
    )
    return [r[0] for r in cur.fetchall()]


def test_caller_records_own_visit_twice(db_conn, make_user, make_course):
    owner = make_user(role="professor")
    student = make_user(role="student")
    course = make_course(owner)
    with db_conn.cursor() as cur:
        _as_user(cur, student)
        cur.execute("SELECT public.upsert_course_visit(%s, %s)", (str(student), str(course)))
        cur.execute("SELECT public.upsert_course_visit(%s, %s)", (str(student), str(course)))
        _reset_user(cur)
        assert _visits(cur, student, course) == [2]


def test_caller_cannot_record_visit_for_someone_else(db_conn, make_user, make_course):
    owner = make_user(role="professor")
    victim = make_user(role="student")
    attacker = make_user(role="student")
    course = make_course(owner)
    with db_conn.cursor() as cur:
        _as_user(cur, attacker)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute("SELECT public.upsert_course_visit(%s, %s)", (str(victim), str(course)))
        _reset_user(cur)
        assert _visits(cur, victim, course) == []


def test_anon_cannot_execute(db_conn, make_user, make_course):
    owner = make_user(role="professor")
    course = make_course(owner)
    with db_conn.cursor() as cur:
        cur.execute("SET ROLE anon")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute("SELECT public.upsert_course_visit(%s, %s)", (str(owner), str(course)))
        cur.execute("RESET ROLE")
