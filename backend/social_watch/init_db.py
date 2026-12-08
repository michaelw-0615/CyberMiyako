
"""
CyberMiyako - Social Watch Database Initialization

Run from backend/:

    python -m social_watch.init_db
"""

from .config import (
    SOCIAL_DB_PATH,
    SOCIAL_SOURCES_PATH,
)

from .database import (
    initialize_database,
    sync_sources_from_json,
    get_database_stats,
    get_sources,
    get_connection,
)


def main():

    print("=" * 60)

    print("CyberMiyako - Social Watch")

    print("Database Initialization")

    print("=" * 60)

    print(f"\nDatabase path:\n{SOCIAL_DB_PATH}")

    print(f"\nSources path:\n{SOCIAL_SOURCES_PATH}")

    print("\n[1/4] Initializing database...")

    initialize_database()

    print("Database initialization completed.")

    print("\n[2/4] Synchronizing sources...")

    source_count = sync_sources_from_json()

    print(f"{source_count} sources synchronized.")

    print("\n[3/4] Checking database integrity...")

    conn = get_connection()

    try:

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        foreign_key_errors = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if integrity != "ok":
            raise RuntimeError(
                "SQLite integrity check failed."
            )

        if foreign_key_errors:
            raise RuntimeError(
                "Foreign key validation failed."
            )

        print("Integrity check: OK")

        print("Foreign key check: OK")

    finally:

        conn.close()

    print("\n[4/4] Database statistics...")

    stats = get_database_stats()

    for table, count in stats.items():

        print(f"{table:<24} {count}")

    print("\nConfigured sources:")

    for source in get_sources():

        status = (
            "ENABLED"
            if source["enabled"]
            else "DISABLED"
        )

        print(
            f" - {source['name']} | "
            f"{source['platform']} | "
            f"{source['handle']} | "
            f"{status}"
        )

    print("\n" + "=" * 60)

    print("Social Watch database is ready.")

    print("=" * 60)


if __name__ == "__main__":

    main()
