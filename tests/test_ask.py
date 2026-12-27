"""The question interface, against the built warehouse."""

import duckdb
import pytest

from retailiq import ask, config, questions


@pytest.fixture
def conn():
    if not config.DUCKDB_PATH.exists():
        pytest.skip("build the warehouse first (see README)")
    with ask.connect() as connection:
        yield connection


@pytest.mark.parametrize("question", questions.QUESTIONS, ids=lambda q: q.example)
def test_each_question_finds_itself_and_answers(conn, question):
    assert questions.find(question.example) is question
    _, rows = ask.run(conn, question.sql)
    assert len(rows) > 0
    assert "{" not in question.answer.format(**rows.iloc[0].to_dict())


def test_unknown_question_is_not_guessed():
    assert questions.find("what is the weather tomorrow?") is None


@pytest.mark.parametrize("sql", [
    "create table x (a int)",
    "delete from rpt_attention",
    "select * from read_text('/etc/hosts')",
    "set enable_external_access = true",
])
def test_the_connection_refuses_even_without_the_guard(conn, sql):
    with pytest.raises(duckdb.Error):
        conn.execute(sql).fetchall()
