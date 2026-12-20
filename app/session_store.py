"""Session checks run in the same PostgreSQL transaction as the request."""
import hashlib
import hmac
import time

from sqlalchemy import text


def digest(db, token):
    url = db.get_bind().url.render_as_string(hide_password=True)
    return hashlib.sha256((url + "\0" + token).encode()).digest()


def binding(key, uid, issued, expires, password_hash):
    return hmac.digest(password_hash.encode(), key + f":{uid}:{issued}:{expires}".encode(), "sha256")


def issue(db, token, row, ttl):
    now = int(time.time())
    until = now + ttl
    key = digest(db, token)
    db.execute(text("DELETE FROM login_sessions WHERE expires_at<=:now"), {"now": now})
    db.execute(text("""INSERT INTO login_sessions(digest,user_id,issued_at,expires_at,binding)
                       VALUES (:key,:uid,:now,:until,:proof)"""),
               dict(key=key, uid=row.id, now=now, until=until,
                    proof=binding(key, row.id, now, until, row.password_hash)))


def resolve(db, token, ttl):
    if not token or len(token) != 43:
        return None
    key = digest(db, token)
    row = db.execute(text("""SELECT s.user_id,s.issued_at,s.expires_at,s.binding,u.password_hash
                             FROM login_sessions s JOIN users u ON u.id=s.user_id
                             WHERE s.digest=:key"""), {"key": key}).one_or_none()
    if row is None:
        return None
    uid, issued, expires, proof, password_hash = row
    if issued <= time.time() < expires <= issued + ttl:
        if hmac.compare_digest(proof, binding(key, uid, issued, expires, password_hash)):
            return uid
    # A 401 rolls back the request transaction. Persist invalidation separately.
    with db.get_bind().begin() as conn:
        conn.execute(text("DELETE FROM login_sessions WHERE digest=:key"), {"key": key})
    return None


def revoke(db, token):
    db.execute(text("DELETE FROM login_sessions WHERE digest=:key"), {"key": digest(db, token)})
