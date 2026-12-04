"""Bounded in-memory operator browser sessions; restart invalidates all."""
import hmac
import secrets
import threading
import time
from http.cookies import SimpleCookie
from .auth import Unauthorized,Forbidden

COOKIE="__Host-aethergrid"
class Sessions:
    def __init__(self):
        self.items={}
        self.lock=threading.Lock()
    def create(self):
        with self.lock:
            now=time.monotonic()
            self.items={k:v for k,v in self.items.items() if v[1]>now}
            if len(self.items)>=32:raise Forbidden("session limit")
            sid=secrets.token_urlsafe(32)
            csrf=secrets.token_urlsafe(32)
            self.items[sid]=(csrf,now+3600)
            return sid,csrf
    def resolve(self,header):
        if not header or len(header)>4096:raise Unauthorized("login required")
        cookie=SimpleCookie()
        try:cookie.load(header)
        except Exception:raise Unauthorized("invalid cookie")
        if COOKIE not in cookie:raise Unauthorized("login required")
        sid=cookie[COOKIE].value
        with self.lock:
            row=self.items.get(sid)
            if not row or row[1]<=time.monotonic():raise Unauthorized("session expired")
            return sid,row[0]
    def check(self,header,csrf=None,mutation=False):
        sid,value=self.resolve(header)
        if mutation and (not isinstance(csrf,str) or not hmac.compare_digest(csrf,value)):
            raise Forbidden("CSRF")
        return sid,value
    def revoke(self,sid):
        with self.lock:self.items.pop(sid,None)
