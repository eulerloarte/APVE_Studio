"""Inspect and provision only APVE resources on an operator-confirmed PostgreSQL server."""

import argparse
import getpass
import hashlib
import json
import os
import sys
from collections.abc import Sequence

import psycopg
from psycopg import Connection, sql
from psycopg.conninfo import conninfo_to_dict

DATABASE = "apve"
MIGRATOR = "apve_migrator"
RUNTIME = "apve_app"
SCHEMAS = ("core", "registry", "production", "media", "intelligence", "quality")
ROLES = {MIGRATOR: (2, "APVE_MIGRATOR_PASSWORD"), RUNTIME: (12, "APVE_APP_PASSWORD")}
BOOTSTRAP_LOCK = 3488109059410195975


class BootstrapError(Exception):
    """A configuration conflict that requires operator review."""


def connect(dsn: str, database: str) -> Connection:
    return psycopg.connect(
        dsn,
        dbname=database,
        application_name="apve-bootstrap",
        connect_timeout=5,
        options="-c search_path=pg_catalog -c statement_timeout=15000 -c lock_timeout=5000",
        autocommit=True,
    )


def server_identity(connection: Connection) -> str:
    row = connection.execute(
        "SELECT system_identifier::text FROM pg_catalog.pg_control_system()"
    ).fetchone()
    if row is None:
        raise BootstrapError("El servidor no devolvió un identificador.")
    return str(row[0])


def role_state(connection: Connection, name: str) -> int | None:
    row = connection.execute(
        """SELECT rolcanlogin, rolinherit, rolsuper, rolcreatedb, rolcreaterole,
                  rolreplication, rolbypassrls, rolconnlimit,
                  EXISTS(SELECT 1 FROM pg_auth_members WHERE member = r.oid OR roleid = r.oid)
           FROM pg_roles r WHERE rolname = %s""",
        (name,),
    ).fetchone()
    if row is None:
        return None
    expected = (True, False, False, False, False, False, False)
    limit = int(row[7])
    if tuple(row[:7]) != expected or row[8] or not 1 <= limit <= ROLES[name][0]:
        raise BootstrapError(f"El rol existente {name} tiene atributos o membresías inesperados.")
    return limit


def database_exists(connection: Connection) -> bool:
    row = connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DATABASE,)).fetchone()
    return row is not None


def verify_database_acl(connection: Connection) -> None:
    row = connection.execute(
        "SELECT pg_get_userbyid(datdba), datallowconn, datistemplate FROM pg_database WHERE datname = %s",
        (DATABASE,),
    ).fetchone()
    if row != (MIGRATOR, True, False):
        raise BootstrapError(
            "La base apve existente tiene un propietario o configuración inesperados."
        )

    grants = connection.execute(
        """SELECT acl.privilege_type, acl.is_grantable, pg_get_userbyid(acl.grantor),
                  CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END
           FROM pg_database d,
                aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) acl
           WHERE d.datname = %s AND acl.grantee <> d.datdba""",
        (DATABASE,),
    ).fetchall()
    if grants != [("CONNECT", False, MIGRATOR, RUNTIME)]:
        raise BootstrapError("La ACL existente de la base apve difiere de los permisos esperados.")

    permissions = connection.execute(
        """SELECT has_database_privilege(%s, %s, 'CONNECT'),
                  has_database_privilege(%s, %s, 'CREATE'),
                  has_database_privilege(%s, %s, 'TEMP')""",
        (RUNTIME, DATABASE, RUNTIME, DATABASE, RUNTIME, DATABASE),
    ).fetchone()
    if permissions != (True, False, False):
        raise BootstrapError("Los privilegios efectivos del rol apve_app son inesperados.")


def existing_schema(connection: Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = %s", (name,)
    ).fetchone()
    if row is None:
        return False
    if row != (MIGRATOR,):
        raise BootstrapError(f"El esquema existente {name} tiene un propietario inesperado.")

    grants = connection.execute(
        """SELECT acl.privilege_type, acl.is_grantable, pg_get_userbyid(acl.grantor),
                  CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END
           FROM pg_namespace n,
                aclexplode(coalesce(n.nspacl, acldefault('n', n.nspowner))) acl
           WHERE n.nspname = %s AND acl.grantee <> n.nspowner""",
        (name,),
    ).fetchall()
    if grants != [("USAGE", False, MIGRATOR, RUNTIME)]:
        raise BootstrapError(f"Los privilegios del esquema existente {name} son inesperados.")

    default_grants = connection.execute(
        """SELECT d.defaclobjtype::text, acl.privilege_type, acl.is_grantable,
                  pg_get_userbyid(acl.grantor),
                  CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_get_userbyid(acl.grantee) END
           FROM pg_default_acl d JOIN pg_namespace n ON n.oid = d.defaclnamespace
           CROSS JOIN LATERAL aclexplode(d.defaclacl) acl
           WHERE n.nspname = %s AND d.defaclrole = %s::regrole AND acl.grantee <> d.defaclrole""",
        (name, MIGRATOR),
    ).fetchall()
    expected = {
        (kind, permission, False, MIGRATOR, RUNTIME)
        for kind, permission in (
            ("r", "SELECT"),
            ("r", "INSERT"),
            ("r", "UPDATE"),
            ("r", "DELETE"),
            ("S", "USAGE"),
        )
    }
    if set(default_grants) != expected:
        raise BootstrapError(
            f"Los privilegios por defecto del esquema existente {name} son inesperados."
        )
    return True


def create_schema(connection: Connection, name: str) -> None:
    schema = sql.Identifier(name)
    owner = sql.Identifier(MIGRATOR)
    runtime = sql.Identifier(RUNTIME)
    connection.execute(sql.SQL("CREATE SCHEMA {} AUTHORIZATION {}").format(schema, owner))
    connection.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, runtime))
    connection.execute(
        sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
        ).format(owner, schema, runtime)
    )
    connection.execute(
        sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} GRANT USAGE ON SEQUENCES TO {}"
        ).format(owner, schema, runtime)
    )


def initial_password(variable: str) -> str:
    password = os.environ.get(variable)
    if password is None and sys.stdin.isatty():
        password = getpass.getpass(f"Contraseña inicial para {variable}: ")
        if password != getpass.getpass("Confirma la contraseña: "):
            raise BootstrapError("Las contraseñas ingresadas difieren.")
    if not password or len(password) < 16 or "\x00" in password:
        raise BootstrapError(
            f"Proporciona un secreto PostgreSQL de al menos 16 caracteres en {variable}."
        )
    return password


def create_role(connection: Connection, name: str, password: str) -> None:
    limit, _ = ROLES[name]
    verifier = connection.pgconn.encrypt_password(
        password.encode(connection.info.encoding), name.encode("ascii"), b"scram-sha-256"
    ).decode("ascii")
    connection.execute(
        sql.SQL(
            "CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION "
            "NOBYPASSRLS CONNECTION LIMIT {} PASSWORD {}"
        ).format(sql.Identifier(name), sql.Literal(limit), sql.Literal(verifier))
    )


def create_database(connection: Connection) -> None:
    database = sql.Identifier(DATABASE)
    connection.execute(
        sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ALLOW_CONNECTIONS false").format(
            database, sql.Identifier(MIGRATOR)
        )
    )
    with connection.transaction():
        connection.execute(
            sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(database)
        )
        connection.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, sql.Identifier(RUNTIME))
        )
        connection.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(database))


def provision_schemas(dsn: str, expected_system_id: str, *, new_database: bool) -> str:
    with connect(dsn, DATABASE) as database, database.transaction():
        identity = database.execute("SELECT current_database()").fetchone()
        if identity != (DATABASE,) or server_identity(database) != expected_system_id:
            raise BootstrapError("El destino cambió durante el aprovisionamiento.")

        if new_database:
            database.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            database.execute(
                "REVOKE EXECUTE ON FUNCTION pg_catalog.pg_control_system() FROM PUBLIC"
            )
            database.execute(
                sql.SQL("GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO {}").format(
                    sql.Identifier(MIGRATOR)
                )
            )

        permissions = database.execute(
            """SELECT has_schema_privilege(%s, 'public', 'CREATE'),
                      has_function_privilege(%s, 'pg_catalog.pg_control_system()', 'EXECUTE'),
                      has_function_privilege(%s, 'pg_catalog.pg_control_system()', 'EXECUTE')""",
            (RUNTIME, MIGRATOR, RUNTIME),
        ).fetchone()
        if permissions != (False, True, False):
            raise BootstrapError(
                "La base apve tiene privilegios efectivos de public o identidad inesperados."
            )
        missing = [name for name in SCHEMAS if not existing_schema(database, name)]
        unsafe_schema = database.execute(
            """SELECT nspname FROM pg_namespace
               WHERE has_schema_privilege(%s, oid, 'CREATE') AND nspname !~ '^pg_(temp|toast_temp)_' LIMIT 1""",
            (RUNTIME,),
        ).fetchone()
        if unsafe_schema is not None:
            raise BootstrapError("El runtime tiene DDL sobre un esquema existente de apve.")

        for name in missing:
            create_schema(database, name)

        extension = database.execute(
            "SELECT installed_version FROM pg_available_extensions WHERE name = 'pg_trgm'"
        ).fetchone()
        if extension is None:
            return "unavailable"
        if extension[0] is None:
            database.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(MIGRATOR)))
            database.execute("CREATE EXTENSION pg_trgm WITH SCHEMA public")
            database.execute("RESET ROLE")
            return "installed"
        return "present"


def foreign_database_fingerprint(connection: Connection) -> str:
    metadata = connection.execute(
        """SELECT datname::text, datdba, datacl::text, datconnlimit, datallowconn
           FROM pg_database WHERE datname <> %s ORDER BY datname""",
        (DATABASE,),
    ).fetchall()
    return hashlib.sha256(json.dumps(metadata, ensure_ascii=False).encode()).hexdigest()


def bootstrap(dsn: str, expected_system_id: str | None) -> dict[str, object]:
    with connect(dsn, "postgres") as connection:
        system_id = server_identity(connection)
        server = connection.execute(
            "SELECT current_database(), inet_server_addr()::text, inet_server_port(), current_setting('server_version')"
        ).fetchone()
        if server is None or server[0] != "postgres":
            raise BootstrapError(
                "La conexión administrativa debe usar la base de mantenimiento postgres."
            )
        report: dict[str, object] = {
            "system_identifier": system_id,
            "address": server[1],
            "port": server[2],
            "server_version": server[3],
        }
        if expected_system_id is None:
            roles = connection.execute(
                "SELECT rolname::text FROM pg_roles WHERE rolname = ANY(%s) ORDER BY rolname",
                (list(ROLES),),
            ).fetchall()
            return report | {
                "apve_database": database_exists(connection),
                "apve_roles": [row[0] for row in roles],
            }
        if system_id != expected_system_id:
            raise BootstrapError("El servidor no coincide con el identificador confirmado.")

        lock = connection.execute("SELECT pg_try_advisory_lock(%s)", (BOOTSTRAP_LOCK,)).fetchone()
        if lock != (True,):
            raise BootstrapError("Hay otro proceso de bootstrap APVE en ejecución.")

        initial_fingerprint = foreign_database_fingerprint(connection)
        new_database = not database_exists(connection)
        if not new_database:
            verify_database_acl(connection)
        new_roles = {
            role: initial_password(variable)
            for role, (_, variable) in ROLES.items()
            if role_state(connection, role) is None
        }
        with connection.transaction():
            for role, password in new_roles.items():
                create_role(connection, role, password)
        if new_database:
            create_database(connection)
        verify_database_acl(connection)

        extension = provision_schemas(dsn, system_id, new_database=new_database)
        foreign_role_access = connection.execute(
            """SELECT count(*) FROM pg_database
               WHERE datname <> %s AND datallowconn AND has_database_privilege(%s, oid, 'CONNECT')""",
            (DATABASE, RUNTIME),
        ).fetchone()
        if foreign_database_fingerprint(connection) != initial_fingerprint:
            raise BootstrapError(
                "Cambió la metadata de otras bases durante la operación. Revisa la actividad administrativa."
            )
        return report | {
            "apve_database": "created" if new_database else "present",
            "created_roles": list(new_roles),
            "pg_trgm": extension,
            "foreign_database_catalog_unchanged": True,
            "runtime_other_database_connect_acl_count": foreign_role_access[0]
            if foreign_role_access
            else None,
        }


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "inspect",
        help="Inspect the PostgreSQL endpoint and APVE resource names without altering it.",
    )
    apply = subparsers.add_parser(
        "apply", help="Provision APVE resources after explicit destination confirmation."
    )
    apply.add_argument("--expected-system-id", required=True)
    options = parser.parse_args(arguments)
    try:
        dsn = os.environ.get("APVE_BOOTSTRAP_DATABASE_URL", "")
        params = conninfo_to_dict(dsn)
        if not params.get("host") or not params.get("port") or not params.get("user"):
            raise BootstrapError(
                "APVE_BOOTSTRAP_DATABASE_URL requiere host, puerto y usuario administrativo explícitos."
            )
        if params.get("dbname") not in (None, "postgres") or params.get("service"):
            raise BootstrapError("Usa una conexión directa a la base de mantenimiento postgres.")
        report = bootstrap(dsn, getattr(options, "expected_system_id", None))
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    except BootstrapError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except psycopg.Error as exc:
        print(
            f"PostgreSQL rechazó la operación ({exc.sqlstate or exc.__class__.__name__}). Revisa destino y permisos.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
