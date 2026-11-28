"""Access boundary for a shared, synthetic demonstration (not enterprise identity).

Local development accepts loopback transport only. Render always requires a
configured HTTPS origin and a strong shared HTTP Basic secret. Never put this
secret in frontend code, URLs, SQLite, exports or logs.
"""
import base64
from collections import OrderedDict, deque
from dataclasses import dataclass
import hashlib
import ipaddress
import os
from pathlib import Path
import re
import secrets
from time import monotonic
from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from backend.runtime import ephemeral_demo_enabled, ephemeral_database_path


def loopback_transport(scope):
    client=scope.get('client')
    if not client:return False
    # Starlette's in-process transport is not a network hostname or HTTP header.
    if client[0]=='testclient':return True
    try:return ipaddress.ip_address(client[0]).is_loopback
    except ValueError:return False


def canonical_origin(value):
    try:
        parsed=urlsplit(value)
        port=parsed.port
        if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
            return None
        if parsed.path not in ('','/') or parsed.query or parsed.fragment:return None
        host=parsed.hostname.lower()
        if ':' in host:host='['+host+']'
        suffix='' if port is None or (parsed.scheme,port) in (('https',443),('http',80)) else ':'+str(port)
        return parsed.scheme+'://'+host+suffix
    except (ValueError,TypeError):return None


@dataclass(frozen=True,repr=False)
class AccessSettings:
    protected:bool
    username:bytes=b''
    password_digest:bytes=b''
    origin:str|None=None
    write_limit:int=20
    export_limit:int=20
    ephemeral_demo:bool=False

    @classmethod
    def from_environment(cls):
        mode=os.environ.get('MATRIQ_ACCESS_MODE','auto')
        if mode not in ('auto','protected'):
            raise ValueError('MATRIQ_ACCESS_MODE must be auto or protected; unrestricted mode is not supported.')
        render=bool(os.environ.get('RENDER') or os.environ.get('RENDER_SERVICE_ID'))
        password=os.environ.get('MATRIQ_DEMO_PASSWORD','')
        protected=render or mode=='protected' or bool(password)
        ephemeral=ephemeral_demo_enabled()
        if ephemeral and not protected:
            raise ValueError('Ephemeral demo storage requires protected mode and synthetic data.')
        if not protected:return cls(False)
        if os.environ.get('MATRIQ_SYNTHETIC_DEMO')!='true':
            raise ValueError('Protected mode requires MATRIQ_SYNTHETIC_DEMO=true. Use synthetic records only.')
        username=os.environ.get('MATRIQ_DEMO_USERNAME','demo')
        if not re.fullmatch(r'[A-Za-z0-9_@.-]{1,80}',username):
            raise ValueError('MATRIQ_DEMO_USERNAME must contain 1–80 supported ASCII characters.')
        if len(password)<24 or len(password.encode())>512 or password.strip()!=password:
            raise ValueError('MATRIQ_DEMO_PASSWORD must be a strong secret of at least 24 characters, without outer whitespace.')
        origin=canonical_origin(os.environ.get('MATRIQ_PUBLIC_ORIGIN') or os.environ.get('RENDER_EXTERNAL_URL',''))
        if origin is None:raise ValueError('Set MATRIQ_PUBLIC_ORIGIN to the exact public HTTPS origin.')
        host=urlsplit(origin).hostname
        if not origin.startswith('https://'):
            try:local=ipaddress.ip_address(host).is_loopback
            except ValueError:local=host in ('localhost','testserver')
            if render or not local:raise ValueError('Public protected origins must use HTTPS.')
        if ephemeral:
            ephemeral_database_path()
        elif render:
            configured_db=os.environ.get('MATRIQ_DB_PATH','')
            if not configured_db or not Path(configured_db).is_absolute():
                raise ValueError('Render requires an explicit absolute MATRIQ_DB_PATH on a persistent disk.')
        limits=[]
        for name in ('MATRIQ_WRITE_REQUESTS_PER_MINUTE','MATRIQ_EXPORTS_PER_MINUTE'):
            try:limit=int(os.environ.get(name,'20'))
            except ValueError:raise ValueError(name+' must be an integer from 1 to 120.') from None
            if not 1<=limit<=120:raise ValueError(name+' must be an integer from 1 to 120.')
            limits.append(limit)
        return cls(True,username.encode(),hashlib.sha256(password.encode()).digest(),origin,*limits,ephemeral)


class DemoAccessMiddleware:
    """Authenticate before parsing bodies, check browser origins, bound demo work."""
    def __init__(self,app):
        self.app=app
        self.buckets=OrderedDict()
        self.in_flight=0
        self.settings=None

    def over_limit(self,key,limit):
        now=monotonic()
        bucket=self.buckets.pop(key,deque())
        while bucket and bucket[0]<=now-60:bucket.popleft()
        exceeded=len(bucket)>=limit
        if not exceeded:bucket.append(now)
        self.buckets[key]=bucket
        while len(self.buckets)>1024:self.buckets.popitem(last=False)
        return exceeded

    async def __call__(self,scope,receive,send):
        if scope['type']!='http':return await self.app(scope,receive,send)
        async def secured_send(message):
            if message['type']=='http.response.start':
                headers=[(k,v) for k,v in message.get('headers',[]) if k.lower() not in
                         (b'cache-control',b'x-content-type-options',b'x-frame-options',b'referrer-policy')]
                headers.extend([(b'cache-control',b'no-store'),(b'x-content-type-options',b'nosniff'),
                                (b'x-frame-options',b'DENY'),(b'referrer-policy',b'same-origin')])
                if scope['scheme']=='https':headers.append((b'strict-transport-security',b'max-age=31536000'))
                message={**message,'headers':headers}
            await send(message)
        async def deny(code,text,headers=None):
            await JSONResponse({'detail':text},status_code=code,headers=headers)(scope,receive,secured_send)
        settings=getattr(scope['app'].state,'access_settings',None)
        if settings is None:return await deny(503,'Application startup has not completed.')
        if settings is not self.settings:
            self.settings=settings
            self.buckets.clear()
            self.in_flight=0
        path=scope.get('path','').rstrip('/')
        if path=='/api/health' and scope['method']=='GET':
            return await self.app(scope,receive,secured_send)
        raw_headers=scope.get('headers',[])
        hosts=[v.decode('latin1') for k,v in raw_headers if k.lower()==b'host']
        if len(hosts)!=1:return await deny(400,'One valid Host header is required.')
        origin=canonical_origin(scope['scheme']+'://'+hosts[0])
        if settings.protected:
            if origin!=settings.origin:return await deny(400,'Request origin does not match the configured public origin.')
            # Only ASGI's trusted transport scheme is used, never arbitrary X-Forwarded headers.
            if scope['scheme']!='https' and not loopback_transport(scope):return await deny(400,'HTTPS is required.')
            authorizations=[v for k,v in raw_headers if k.lower()==b'authorization']
            valid=False
            try:
                if len(authorizations)!=1 or len(authorizations[0])>2048:raise ValueError()
                scheme,token=authorizations[0].split(b' ',1)
                if scheme.lower()!=b'basic':raise ValueError()
                user,separator,password=base64.b64decode(token,validate=True).partition(b':')
                valid_user=secrets.compare_digest(user,settings.username)
                valid_password=secrets.compare_digest(hashlib.sha256(password).digest(),settings.password_digest)
                valid=bool(separator) and valid_user and valid_password
            except (ValueError,TypeError):pass
            if not valid:
                client=scope.get('client') or ('unknown',0)
                if self.over_limit(('login',client[0]),10):return await deny(429,'Too many login attempts.',{'Retry-After':'60'})
                return await deny(401,'Demo login required.',{'WWW-Authenticate':'Basic realm="MATRIQ synthetic demo", charset="UTF-8"'})
        else:
            if not loopback_transport(scope):return await deny(403,'Local mode is loopback-only. Configure protected demo access before public use.')
            if origin is None or urlsplit(origin).hostname not in ('localhost','127.0.0.1','::1','testserver'):
                return await deny(400,'Local mode requires a loopback Host.')
        mutating=scope['method'] not in ('GET','HEAD','OPTIONS')
        export=path=='/api/export'
        if mutating or export:
            origins=[v.decode('latin1') for k,v in raw_headers if k.lower()==b'origin']
            if origins and (len(origins)!=1 or canonical_origin(origins[0])!=origin):
                return await deny(403,'Cross-origin modification or export requests are not allowed.')
            if any(k.lower()==b'sec-fetch-site' and v==b'cross-site' for k,v in raw_headers):
                return await deny(403,'Cross-site modification or export requests are not allowed.')
        heavy=settings.protected and (mutating or export)
        if heavy:
            action='export' if export else 'write'
            # One shared demo credential: limits are global per process, not spoofable per-IP quotas.
            if self.over_limit((action,'demo'),settings.export_limit if export else settings.write_limit):
                return await deny(429,'Demo request limit reached. Retry after one minute.',{'Retry-After':'60'})
            if self.in_flight>=2:return await deny(429,'Two demo jobs are already active. Retry shortly.',{'Retry-After':'1'})
            self.in_flight+=1
        try:await self.app(scope,receive,secured_send)
        finally:
            if heavy:self.in_flight-=1
