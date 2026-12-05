"""Pinned loopback data transport; never proxy remote HTML, scripts or filesystems.

The authenticated desktop owns the UI. Its SSH manager chooses a loopback port;
callers cannot choose an upstream URL. A session identity pins every JSON/media
request so a stale tab cannot write through a newly connected deployment. Only
known data routes are forwarded, with local Origin rewritten for the tunnel.
Responses preserve status (especially 409), Range and bounded streaming. Remote
storage keeps atomic saves/merge/history beside the shared files; no browser code
is downloaded from that service. Local capability cookies are never forwarded.
"""
import http.client
import json
import re
from urllib.parse import urlsplit


GET_ROUTES=re.compile(r'/(?:readyz|api/catalog|api/recovery/pending|api/state/[A-Za-z0-9_-]+|media/(?:source|reference)/[^/?#]+)\Z')
POST_ROUTES=re.compile(r'/api/(?:state/[A-Za-z0-9_-]+|recovery/(?:preview|commit)|expert/(?:preview|commit))\Z')


def route_allowed(method,route):
    return bool((GET_ROUTES if method=='GET' else POST_ROUTES if method=='POST' else re.compile(r'(?!)')).fullmatch(route))


def forward(handler,session,route,body=None):
    if not route_allowed(handler.command,route):
        raise ValueError('Unsupported remote data route')
    remote=handler.server.workspace.remote
    target=remote.target(session)
    headers={'Host':'127.0.0.1:'+str(target['port'])}
    if body is not None:
        headers.update({'Content-Type':'application/json','Origin':'http://'+headers['Host']})
    if route.startswith('/media/') and handler.headers.get('Range'):headers['Range']=handler.headers['Range']
    connection=http.client.HTTPConnection('127.0.0.1',target['port'],timeout=120)
    started=False
    try:
        connection.request(handler.command,route,body,headers)
        response=connection.getresponse()
        if route=='/api/catalog' and response.status==200:
            raw=response.read(32_000_001)
            if len(raw)>32_000_000:raise ValueError('Remote catalog is too large')
            value=json.loads(raw);value['remote_storage_version']=value.get('app_version')
            value['app_version']=(handler.server.asset_root/'VERSION').read_text().strip()
            return handler.json(value)
        started=True
        handler.send_response(response.status)
        for name in ('Content-Type','Content-Length','Content-Range','Accept-Ranges'):
            value=response.getheader(name)
            if value is not None:handler.send_header(name,value)
        handler.send_header('Cache-Control','no-store')
        handler.send_header('X-Content-Type-Options','nosniff');handler.end_headers()
        while True:
            block=response.read(65536)
            if not block:break
            handler.wfile.write(block)
    except (OSError,http.client.HTTPException) as error:
        if not started:raise ValueError('Remote data service is unavailable. Preserve pending work and check the tunnel/job.') from error
        handler.close_connection=True  # A cancelled/truncated stream cannot send a second response.
    finally:connection.close()
