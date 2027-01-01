"""Compare the live database with `migrations/access.toml`, in both directions.

It reads PostgreSQL's own catalogue, so it also finds what someone changed by hand.
"""

from __future__ import annotations

import tomllib
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from penstroke.ops import migrate

if TYPE_CHECKING:
    from psycopg import Connection

_COMPANY = (
    "(company_id = (NULLIF(current_setting('penstroke.company_id'::text, true), ''::text))::uuid)"
)
_PERSON = (
    "(person_no = (NULLIF(current_setting('penstroke.person_no'::text, true), ''::text))::integer)"
)
_RULES = {"company": _COMPANY, "person": f"({_COMPANY} AND {_PERSON})"}

# What belongs to PostgreSQL itself, or to an extension, is not ours to check.
_OURS = """
    n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'
    AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.objid = x.oid AND d.deptype = 'e')
"""
_TABLES = f"""
    SELECT x.oid, CASE n.nspname WHEN 'public' THEN '' ELSE n.nspname || '.' END || x.relname,
        x.relkind = 'r', x.relrowsecurity AND x.relforcerowsecurity, pg_get_userbyid(x.relowner),
        ARRAY(SELECT attname::text FROM pg_attribute
              WHERE attrelid = x.oid AND attnum > 0 AND NOT attisdropped ORDER BY attnum)
    FROM pg_class x JOIN pg_namespace n ON n.oid = x.relnamespace
    WHERE x.relkind IN ('r', 'p', 'v', 'm', 'f', 'S') AND {_OURS}
    ORDER BY 2
"""  # noqa: S608 (only the fixed text above)
_POLICIES = """
    SELECT polname, polcmd::text, polpermissive AND polwithcheck IS NULL,
        ARRAY(SELECT COALESCE(rolname, 'PUBLIC')::text FROM unnest(polroles) AS member
              LEFT JOIN pg_roles r ON r.oid = member),
        pg_get_expr(polqual, polrelid)
    FROM pg_policy WHERE polrelid = %s
"""
_GRANTS = """
    SELECT COALESCE(r.rolname, 'PUBLIC'), g.privilege_type, g.is_grantable, g.name
    FROM (
        SELECT a.*, '' AS name FROM pg_class c, aclexplode(c.relacl) a WHERE c.oid = %(table)s
        UNION ALL
        SELECT a.*, t.attname FROM pg_attribute t, aclexplode(t.attacl) a
        WHERE t.attrelid = %(table)s
    ) g LEFT JOIN pg_roles r ON r.oid = g.grantee
    WHERE g.grantee <> (SELECT relowner FROM pg_class WHERE oid = %(table)s)
"""
_ACCOUNTS = """
    SELECT r.rolname,
        rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication,
        EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid),
        has_database_privilege(r.oid, current_database(), 'CREATE') OR EXISTS (
            SELECT FROM pg_namespace WHERE has_schema_privilege(r.oid, oid, 'CREATE')
            AND NOT (nspname = 'public' AND r.rolname = %(migration)s))
    FROM pg_roles r WHERE r.rolname = ANY(%(accounts)s)
"""
_FUNCTIONS = f"""
    SELECT x.proname FROM pg_proc x JOIN pg_namespace n ON n.oid = x.pronamespace
    WHERE x.prosecdef AND {_OURS}
"""  # noqa: S608 (only the fixed text above)


@dataclass(frozen=True, order=True)
class _Grant:
    column: str  # empty for the whole table
    account: str
    permission: str
    can_pass_on: bool = False

    def __str__(self) -> str:
        extra = " and pass it on" if self.can_pass_on else ""
        return f"{self.account} may {self.permission}{extra}"


def find_differences(connection: Connection) -> list[str]:
    """Return one line for each difference. An empty list means that the walls are as designed."""
    contract = tomllib.loads((migrate.FOLDER / "access.toml").read_text(encoding="utf-8"))
    accounts: dict[str, str] = contract["accounts"]
    expected: dict[str, dict[str, Any]] = contract["tables"]
    differences = []
    found = set()
    for oid, name, is_table, has_wall, owner, columns in connection.execute(_TABLES).fetchall():
        found.add(name)
        if name not in expected or not is_table:
            differences.append(f"{name}: exists, but access.toml does not list it as a table")
            continue
        rules = expected[name]
        if owner != accounts["migration"]:
            differences.append(f"{name}: belongs to {owner}")
        if rules["wall"] != "none":
            policies = connection.execute(_POLICIES, [oid]).fetchall()
            wanted = _expected_rules(rules, accounts)
            differences += _check_wall(name, wanted, policies, has_wall=has_wall)
        if "columns" in rules:
            differences += [
                f"{name}.{column}: only on one side, the database or access.toml"
                for column in sorted(set(columns) ^ set(rules["columns"]))
            ]
        live = {
            _Grant(column, account, permission, can_pass_on)
            for account, permission, can_pass_on, column in connection.execute(
                _GRANTS, {"table": oid}
            ).fetchall()
        }
        differences += _compare_grants(name, live, _expected_grants(rules, accounts, columns))
    differences += [f"{name}: does not exist" for name in sorted(expected.keys() - found)]
    return differences + _check_accounts(connection, accounts)


@dataclass(frozen=True)
class _Rule:
    """Which rows an account can reach. Several rules for one account add up."""

    command: str  # as PostgreSQL stores it: * for all, r to read, d to delete
    account: str
    rows: str


def _expected_rules(rules: dict[str, Any], accounts: dict[str, str]) -> set[_Rule]:
    expected = {_Rule("*", "PUBLIC", _RULES[rules["wall"]])}
    if rules["wall"] == "person" and "cleanup" in rules:
        expected |= {_Rule(command, accounts["cleanup"], _COMPANY) for command in "rd"}
    return expected


def _check_wall(
    table: str,
    expected: set[_Rule],
    policies: list[tuple[str, str, bool, list[str], str]],
    *,
    has_wall: bool,
) -> list[str]:
    problems = []
    if not has_wall:
        problems.append(f"{table}: its wall is switched off, or does not apply to the owner")
    found: set[_Rule] = set()
    for name, command, is_plain, roles, rows in policies:
        rules = {_Rule(command, role, rows) for role in roles} if is_plain else set()
        if not rules or rules - expected or rules & found:
            problems.append(f"{table}: wall rule {name} is not one in the design: {rows}")
        found |= rules
    problems += [
        f"{table}: a wall rule for {rule.account} is missing: {rule.rows}"
        for rule in sorted(expected - found, key=str)
    ]
    return problems


def _expected_grants(
    rules: dict[str, Any], accounts: dict[str, str], columns: list[str]
) -> set[_Grant]:
    grants = set()
    fixed = rules.get("set_by_database", [])
    writable = [name for name in columns if name not in fixed] if fixed else [""]
    places = {
        "read": ("SELECT", [""]),
        "add": ("INSERT", writable),
        "change": ("UPDATE", rules.get("change_only", [""])),
        "delete": ("DELETE", [""]),
    }
    for account, role in accounts.items():
        for permission in rules.get(account, []):
            privilege, where = places[permission]
            grants |= {_Grant(column, role, privilege) for column in where}
    grants |= {
        _Grant(column, accounts["cleanup"], "SELECT") for column in rules.get("cleanup_reads", [])
    }
    return grants


def _compare_grants(table: str, live: set[_Grant], expected: set[_Grant]) -> list[str]:
    by_place: defaultdict[str, list[str]] = defaultdict(list)
    for grant in sorted(live - expected):
        by_place[grant.column].append(f"{grant}, but should not")
    for grant in sorted(expected - live):
        by_place[grant.column].append(f"{grant} according to access.toml, but cannot")
    return [
        f"{table}{f'.{column}' if column else ''}: {problem}"
        for column, problems in by_place.items()
        for problem in problems
    ]


def _check_accounts(connection: Connection, accounts: dict[str, str]) -> list[str]:
    roles = list(accounts.values())
    rows = connection.execute(
        _ACCOUNTS, {"accounts": roles, "migration": accounts["migration"]}
    ).fetchall()
    problems = [f"{name}: does not exist" for name in sorted(set(roles) - {row[0] for row in rows})]
    for name, is_powerful, is_member, can_create in rows:
        if is_powerful:
            problems.append(f"{name}: can skip walls, or manage accounts or databases")
        if is_member:
            problems.append(f"{name}: can act as another account")
        if can_create:
            problems.append(f"{name}: can create tables or schemas")
    problems += [
        f"{name}: this function runs with its owner's rights, so it can go around walls"
        for (name,) in connection.execute(_FUNCTIONS).fetchall()
    ]
    return problems
