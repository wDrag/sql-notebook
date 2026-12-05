"""IPython SQL magic with support for standalone Python-style comments."""

from IPython.core.magic import needs_local_scope
from sql.magic import load_ipython_extension as load_sql
from sqlparse import keywords, tokens
from sqlparse.lexer import Lexer


HASH_COMMENT = tokens.Comment.Single.Python
lexer = Lexer()
lexer.default_initialization()
lexer.set_SQL_REGEX([
    (r"(?m:^[ \t]*#[^\r\n]*)", HASH_COMMENT),
    *keywords.SQL_REGEX,
])


def strip_hash_comments(cell):
    """Remove standalone hash comments outside SQL strings and block comments."""
    return "".join(value for token, value in lexer.get_tokens(cell) if token is not HASH_COMMENT)


def load_ipython_extension(shell):
    load_sql(shell)
    execute_sql = shell.find_cell_magic("sql")

    @needs_local_scope
    def sql(line, cell, local_ns=None):
        return execute_sql(line, strip_hash_comments(cell), local_ns=local_ns)

    shell.register_magic_function(sql, magic_kind="cell")
