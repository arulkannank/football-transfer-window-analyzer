"""Static checks on app.py that catch deploy-only Streamlit failures without running the app."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app.py"


def _magic_wrapped_statements(src: str) -> list[tuple[int, str]]:
    """Bare expression statements that Streamlit "magic" would wrap in st.write().

    Mirrors streamlit/runtime/scriptrunner/magic.py: every expression statement is
    st.write()-n except plain function calls, docstrings, yield and await."""
    hits = []
    for node in ast.walk(ast.parse(src)):
        for field in ("body", "orelse", "finalbody"):
            stmts = getattr(node, field, None)
            if not isinstance(stmts, list):
                continue
            for i, stmt in enumerate(stmts):
                if not isinstance(stmt, ast.Expr):
                    continue
                v = stmt.value
                is_docstring = i == 0 and isinstance(v, ast.Constant) and isinstance(v.value, str)
                if is_docstring or isinstance(v, (ast.Call, ast.Await, ast.Yield, ast.YieldFrom)):
                    continue
                hits.append((stmt.lineno, ast.get_source_segment(src, stmt).splitlines()[0]))
    return hits


def test_app_has_no_streamlit_magic_expression_statements():
    # e.g. `st.dataframe(df) if not df.empty else st.info("...")` as a statement is
    # magic-wrapped in st.write(); on Python 3.14 / Streamlit 1.68 that fell through to
    # st.help, which ast.parse()d the half line and crashed the deployed app.
    hits = _magic_wrapped_statements(APP.read_text(encoding="utf-8"))
    assert not hits, "Use an if/else statement instead:\n" + "\n".join(
        f"  app.py:{ln}: {code}" for ln, code in hits)


def test_magic_check_catches_conditional_expression_statement():
    src = 'import streamlit as st\nst.dataframe(1) if True else \\\n    st.info("x")\nst.write("ok")\n'
    assert [ln for ln, _ in _magic_wrapped_statements(src)] == [2]
