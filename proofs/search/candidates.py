"""What the product was compared with and does not use, kept so that others can repeat it."""

from __future__ import annotations

from psycopg import sql

from penstroke.embedding.embed import Model

_BY_MEANING = " UNION ALL SELECT * FROM by_meaning"

GRANITE_SMALL = Model(
    name="ibm-granite/granite-embedding-small-english-r2",
    repository="onnx-community/granite-embedding-small-english-r2-ONNX",
    revision="1dc7835ba0cb9c76a3618d0bf0c427c97671b3c8",
    files={
        "1a1710c20911da8c96179716bf44058e54cca6fa7952cce77be83ef05edae3ee": "config.json",
        "feeb83348dcb033bc6b9d2e1f7906ca9eb2d122845000c9416d894d7c2927149": "tokenizer.json",
        "ce06781b38bb393db68c9e0709bddd31ef5d88f2c6fbb3fd9f369778fb85e451": "tokenizer_config.json",
        "ea97ecdbcc73713039d8d64dbb05e3689495c96657fbd9a18f5bed381be81049": (
            "special_tokens_map.json"
        ),
        "cddb145cd1147ec24a3908b2ca2602b98b20a3d198365cff270b7cb26c98179e": "onnx/model.onnx",
        "86a3a705d4598615894d89540ea71a3d9bbdb17a315e79edcd5dfc737222834b": "onnx/model.onnx_data",
    },
)

# Reciprocal rank fusion: a passage gets 1 / (60 + its place) from each list that has it. Only the
# places count, because the two scores have different scales. 60 is the usual value. Each list has
# 30 candidates. The numbers of a question arrive as a parameter, as in the product.
_MERGED = """
    WITH question AS (
        SELECT string_agg(quote_literal(lexeme), ' | ')::tsquery AS words,
            %(vector)s::halfvec AS meaning
        FROM unnest(to_tsvector('english', %(query)s))
    ), by_words AS (
        SELECT passage_id, row_number() OVER (
            ORDER BY ts_rank_cd(search_text, (SELECT words FROM question), 1) DESC, passage_id
        ) AS place
        FROM passage
        WHERE version_id = %(version)s AND search_text @@ (SELECT words FROM question)
        ORDER BY place LIMIT 30
    ), by_meaning AS (
        SELECT passage_id, row_number() OVER (
            ORDER BY embedding <=> (SELECT meaning FROM question), passage_id) AS place
        FROM passage WHERE version_id = %(version)s
        ORDER BY place LIMIT 30
    ), merged AS (
        SELECT passage_id, sum(1.0 / (60 + place)) AS score
        FROM (SELECT * FROM by_words UNION ALL SELECT * FROM by_meaning) places
        GROUP BY passage_id
    )
    SELECT passage_id, page_path, page_title, heading, body,
        row_number() OVER (ORDER BY score DESC, passage_id) AS rank
    FROM merged JOIN passage USING (passage_id) ORDER BY rank LIMIT %(limit)s
"""


def merged(question: str) -> str:
    """Return the query that merges both lists for this question."""
    text = sql.Literal(question).as_string().replace("%", "%%")
    return _MERGED.replace("%(query)s", text)


def words_only(question: str) -> str:
    """Return the query that uses only the list by words."""
    query = merged(question)
    if query.count(_BY_MEANING) != 1:
        msg = "The merged query has changed"
        raise ValueError(msg)
    return query.replace(_BY_MEANING, "")
