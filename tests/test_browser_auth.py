"""Actual HTTPS requests for session and CSRF controls."""
import http.client
import json
from aethergrid.tls import client_context,check_peer
from test_tls_api import live

def test_browser_session(live):
    factory,admin,store=live
    c=factory(admin)
    origin=f"https://{c.host}:{c.port}"
    def request(method,path,body=None,headers=None):
        conn=http.client.HTTPSConnection(c.host,c.port,context=c.context)
        try:
            conn.connect();check_peer(conn.sock,c.pin)
            h=dict(headers or {})
            if body is not None:h["Content-Type"]="application/json"
            conn.request(method,path,body=None if body is None else json.dumps(body),headers=h)
            response=conn.getresponse();raw=response.read()
            return response.status,response.getheader("Set-Cookie"),raw
        finally:conn.close()
    assert request("GET","/")[0]==200
    assert request("GET","/v1/jobs")[0]==401
    assert request("POST","/v1/session/login",{"credential":admin},{"Origin":"https://evil.example"})[0]==403
    code,cookie,raw=request("POST","/v1/session/login",{"credential":admin},{"Origin":origin})
    assert code==200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    csrf=json.loads(raw)["csrf"];cookie=cookie.split(";")[0]
    h={"Cookie":cookie,"Origin":origin}
    assert request("GET","/v1/jobs",headers=h)[0]==200
    assert request("POST","/v1/scheduler/pause",{},h)[0]==403
    h["X-CSRF-Token"]=csrf
    assert request("POST","/v1/scheduler/pause",{},h)[0]==200
    assert request("POST","/v1/session/logout",{},h)[0]==200
    assert request("GET","/v1/jobs",headers=h)[0]==401
