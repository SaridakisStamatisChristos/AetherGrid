"""One-time pairing and scoped bearer credentials; persisted as hashes."""
import hashlib
import hmac
import re
import secrets
from .domain import ContractError, Conflict, integer, name, canonical
from .store import uid

TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")

class Unauthorized(RuntimeError): pass
class Forbidden(RuntimeError): pass

def token(): return secrets.token_urlsafe(32)

def token_hash(value):
    if not isinstance(value,str) or not TOKEN.fullmatch(value):
        raise Unauthorized("invalid credential")
    return hashlib.sha256(value.encode("ascii")).hexdigest()

class Auth:
    def __init__(self,store):
        self.store=store
        with store.tx() as c:
            c.execute("CREATE TABLE IF NOT EXISTS operator_credential(hash TEXT PRIMARY KEY)")
            c.execute("CREATE TABLE IF NOT EXISTS pair_tokens(hash TEXT PRIMARY KEY,expires INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0)")
            c.execute("CREATE TABLE IF NOT EXISTS worker_credentials(hash TEXT PRIMARY KEY,worker TEXT UNIQUE NOT NULL REFERENCES workers(id))")

    def initialize(self):
        value=token()
        with self.store.tx() as c:
            if c.execute("SELECT 1 FROM operator_credential").fetchone():
                raise Conflict("operator already initialized")
            c.execute("INSERT INTO operator_credential VALUES(?)",(token_hash(value),))
        return value

    def authenticate(self,value,role):
        h=token_hash(value)
        with self.store.connection() as c:
            admin=c.execute("SELECT hash FROM operator_credential WHERE hash=?",(h,)).fetchone()
            if admin and hmac.compare_digest(admin[0],h):
                if role!="operator":
                    raise Forbidden("operator cannot impersonate worker")
                return "operator"
            row=c.execute("SELECT worker_credentials.hash,worker,status FROM worker_credentials JOIN workers ON workers.id=worker_credentials.worker WHERE hash=?",(h,)).fetchone()
            if row and hmac.compare_digest(row["hash"],h) and row["status"]!="REVOKED":
                if role!="worker":
                    raise Forbidden("worker cannot access operator resource")
                return row["worker"]
        raise Unauthorized("invalid credential")

    def pairing(self,ttl_ms=600000):
        integer(ttl_ms,1000,600000)
        t=token()
        with self.store.tx() as c:
            c.execute("DELETE FROM pair_tokens WHERE used=1 OR expires<=?",(self.store.wall(),))
            if c.execute("SELECT COUNT(*) FROM pair_tokens").fetchone()[0]>=64:
                raise Conflict("too many pending enrollments")
            c.execute("INSERT INTO pair_tokens(hash,expires) VALUES(?,?)",(token_hash(t),self.store.wall()+ttl_ms))
            self.store.event(c,"PAIR_CREATED","operator",{"ttl_ms":ttl_ms})
        return t

    def enroll(self,pair,inventory,boot):
        self.store._inventory(inventory)
        name(boot)
        h=token_hash(pair)
        w=uid(); credential=token()
        with self.store.tx() as c:
            row=c.execute("SELECT * FROM pair_tokens WHERE hash=?",(h,)).fetchone()
            if not row or row["used"] or row["expires"]<=self.store.wall():
                raise Unauthorized("invalid pairing credential")
            if c.execute("SELECT COUNT(*) FROM workers WHERE status!='REVOKED'").fetchone()[0]>=64:
                raise Conflict("worker limit")
            c.execute("UPDATE pair_tokens SET used=1 WHERE hash=?",(h,))
            c.execute("INSERT INTO workers VALUES(?,?,?,?,?)",(w,canonical(inventory).decode(),"ACTIVE",self.store.clock(),boot))
            c.execute("INSERT INTO worker_credentials VALUES(?,?)",(token_hash(credential),w))
            self.store.event(c,"ENROLLED",w,{})
        return {"worker":w,"credential":credential}
