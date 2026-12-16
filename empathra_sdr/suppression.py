"""PostgreSQL suppression state. No SQLite or ephemeral filesystem.

Run these operations only against a durable, backed-up production database.
Development verification exercises the free database without retaining
fictitious contacts.
"""
import os


def normalize(address):
    address = address.strip().lower()
    if not address or "@" not in address or len(address) > 254:
        raise ValueError("Invalid address")
    return address


def suppress(conn, address, reason):
    address = normalize(address)
    if reason not in {"reply", "unsubscribe", "bounce", "manual"}:
        raise ValueError("Invalid suppression reason")
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO suppressions(email,reason) VALUES (%s,%s)
            ON CONFLICT(email) DO UPDATE SET reason=EXCLUDED.reason
        """, (address, reason))
        cur.execute("UPDATE prospects SET suppressed=true WHERE lower(email)=%s",
                    (address,))
        cur.execute("""
            INSERT INTO activity(email,action,detail)
            VALUES (%s,'suppressed',%s)
        """, (address, reason))
    conn.commit()


def is_suppressed(conn, address):
    address = normalize(address)
    with conn.cursor() as cur:
        cur.execute("""
          SELECT EXISTS(
             SELECT 1 FROM suppressions WHERE email=%s
             UNION ALL
             SELECT 1 FROM prospects
             WHERE lower(email)=%s AND suppressed=true
          )
        """, (address, address))
        result = cur.fetchone()
        # The dashboard uses psycopg's dict_row; startup integrity checks
        # use tuple_row. Support both without weakening suppression.
        if result is None:
            raise RuntimeError("Suppression lookup returned no result")
        if isinstance(result, dict):
            return bool(next(iter(result.values())))
        return bool(result[0])


def is_send_allowed(conn, address, *, approved=False):
    """Fail closed for all non-approved contacts and any suppression."""
    return approved is True and not is_suppressed(conn, address)


def verify_persistence(connect, *, marker="sdr-persistence-fixture@invalid.example"):
    """Check committed suppression survives a new connection, then clean up.

    Uses a reserved invalid domain. Never sends mail.
    """
    with connect() as conn:
        suppress(conn, marker, "manual")
    with connect() as conn:
        if not is_suppressed(conn, marker):
            raise RuntimeError("Suppression not durable across connections")
        if is_send_allowed(conn, marker, approved=True):
            raise RuntimeError("Suppressed address was eligible")
        with conn.cursor() as cur:
            cur.execute("DELETE FROM activity WHERE email=%s", (marker,))
            cur.execute("DELETE FROM suppressions WHERE email=%s", (marker,))
        conn.commit()
    with connect() as conn:
        if is_suppressed(conn, marker):
            raise RuntimeError("Fixture cleanup failed")
    return True
