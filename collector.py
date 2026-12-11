"""Bounded download/ZIP helpers for explicitly approved public HTTPS sources."""
import hashlib, http.client, io, ipaddress, os, re, socket, ssl, time, zipfile
from urllib.parse import urlsplit
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from PIL import Image, ImageOps

MAX_BYTES = 12 * 1024 * 1024  # compressed input
MAX_JPEG_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_SIDE = 2560
MAX_TOTAL = 20 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
ID = re.compile(r'(?:C(?:0[1-9]|10)|P0[1-3])\Z')


def parse_url(url, allowed):
    if not isinstance(url, str) or len(url) > 2048 or any(ord(c) < 33 or ord(c)>126 for c in url) or '\\' in url:
        raise ValueError('Invalid URL; use encoded HTTPS URL')
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.hostname not in allowed or u.username is not None or u.password is not None or u.port not in (None,443) or u.fragment:
        raise ValueError('Only explicitly allowed HTTPS hosts, port 443, no credentials or fragments')
    return u

class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        super().__init__(host, 443, timeout=8, context=ssl.create_default_context())
        self.ip = ip
    def connect(self):
        raw = socket.create_connection((self.ip,443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close(); raise


class SourceHTTPError(ValueError):
    def __init__(self, status, retry_after=None):
        self.status = status
        self.retry_after = retry_after
        super().__init__(f'HTTP {status}; access restrictions not bypassed')


def retry_after_seconds(value):
    if not value:
        return None
    try:
        return max(0, int(value))
    except (ValueError, OverflowError):
        try:
            dt = parsedate_to_datetime(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return max(0, int((dt - datetime.now(timezone.utc)).total_seconds()) + 1)
        except (ValueError, TypeError, OverflowError):
            return None


def user_agent():
    # Use a truthful identifier and a public operator contact; never include secrets.
    contact = os.environ.get('IMAGE_COLLECTOR_CONTACT', '').strip()
    if not contact:
        return 'PersonalImageCollector/1.3 (personal editorial image collection)'
    if len(contact)>240 or not re.fullmatch(r'[!-~]+', contact) or any(c in contact for c in '()<>'):
        raise ValueError('IMAGE_COLLECTOR_CONTACT must be a public ASCII email or HTTPS contact-page URL')
    if contact.startswith('https://'):
        u=urlsplit(contact)
        if not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError('Use a public contact-page URL without credentials, query or fragment')
    elif not re.fullmatch(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}', contact):
        raise ValueError('Use a public email address or HTTPS contact-page URL')
    return f'PersonalImageCollector/1.3 ({contact})'


def source_retry_after(status, value):
    delay=retry_after_seconds(value)
    # When the origin provides no usable delay, be more conservative.
    if delay is None:
        return {429:300,503:120}.get(status)
    return delay


def fetch_public(url, allowed, deadline, content_types, max_bytes, accept):
    u = parse_url(url, allowed)
    ips = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in ips):
        raise ValueError('Non-public DNS address rejected')
    ip = next((x for x in ips if ':' not in x),ips[0])
    conn = PinnedHTTPS(u.hostname,ip)
    try:
        conn.request('GET', (u.path or '/') + ('?' + u.query if u.query else ''), headers={'User-Agent':user_agent(),'Accept':accept,'Accept-Encoding':'identity'})
        r = conn.getresponse()
        if r.status != 200: raise SourceHTTPError(r.status, source_retry_after(r.status, r.getheader('Retry-After')))
        if r.getheader('Content-Type','').split(';')[0].lower().strip() not in content_types:
            raise ValueError('Unsupported response content type')
        if int(r.getheader('Content-Length','0')) > max_bytes: raise ValueError('File exceeds size limit')
        data = bytearray()
        while True:
            if time.monotonic()>deadline: raise TimeoutError('Batch time limit')
            chunk = r.read1(65536)
            if not chunk: break
            data.extend(chunk)
            if len(data)>max_bytes: raise ValueError('File exceeds size limit')
        return bytes(data)
    finally:
        conn.close()


def fetch(url, allowed, deadline):
    return fetch_public(url, allowed, deadline, ('image/jpeg','image/png','image/webp'), MAX_BYTES, 'image/jpeg,image/png,image/webp')


def jpg(raw):
    if len(raw)>MAX_BYTES: raise ValueError('File exceeds size limit')
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>MAX_PIXELS or getattr(im,'n_frames',1)!=1:
            raise ValueError('Unsupported or oversized image')
        im.verify()
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        orientation=im.getexif().get(274,1)
        oriented=ImageOps.exif_transpose(im)
        oriented.thumbnail((MAX_SIDE,MAX_SIDE),Image.Resampling.LANCZOS)
        if oriented.mode=='RGB': rgb=oriented
        elif 'A' in oriented.getbands() or 'transparency' in oriented.info:
            rgba=oriented.convert('RGBA'); rgb=Image.new('RGB',rgba.size,'white'); rgb.paste(rgba,mask=rgba.getchannel('A'))
        else: rgb=oriented.convert('RGB')
        pixel_hash=hashlib.sha256(str(rgb.size).encode()+rgb.tobytes()).hexdigest()
        if im.format=='JPEG' and orientation==1 and im.mode=='RGB' and im.size==rgb.size and len(raw)<=MAX_JPEG_BYTES:
            data=raw
        else:
            for quality in (95,90,85,80,70):
                out=io.BytesIO(); rgb.save(out,'JPEG',quality=quality); data=out.getvalue()
                if len(data)<=MAX_JPEG_BYTES: break
    if len(data)>MAX_JPEG_BYTES: raise ValueError('Converted JPEG exceeds size limit')
    with Image.open(io.BytesIO(data)) as check:
        check.load()
        if check.format!='JPEG': raise ValueError('Not JPEG')
        w,h=check.size
    return data, {'width':w,'height':h,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'pixel_hash':pixel_hash}


def path(ident): return ('05_연예인사진/' if ident.startswith('C') else '06_제품사진/')+ident+'.jpg'


def build_zip(files,rows,article='',keywords='',verification='',prefix='',history=None):
    import json
    if not files: raise ValueError('No real images')
    if prefix and (not prefix.endswith('/') or any(x in ('','.','..') for x in prefix[:-1].split('/')) or '\\' in prefix or ':' in prefix or prefix.startswith('/')): raise ValueError('Invalid ZIP prefix')
    texts={'01_블로그원고.txt':article,'02_키워드분석.txt':keywords,'03_이미지검증로그.txt':verification}
    if any(len(t)>30000 for t in texts.values()): raise ValueError('Text too long')
    c=sum(k.startswith('C') for k in files); p=len(files)-c
    if article:
        expected=set(files); markers=re.findall(r'\[이미지 (C(?:0[1-9]|10)|P0[1-3]) — ([^\]\r\n]+)\]',article)
        if {k for k,v in markers}!=expected or len(markers)!=len(expected) or any(v!=path(k) for k,v in markers): raise ValueError('Article image ID/path mapping mismatch')
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for k,data in files.items(): z.writestr(prefix+path(k),data)
        for name,t in texts.items():
            if t: z.writestr(prefix+name,t.encode('utf-8-sig'))
        z.writestr(prefix+'04_이미지목록_출처.txt',json.dumps(rows,ensure_ascii=False,indent=2).encode('utf-8-sig'))
        z.writestr(prefix+'00_검수결과.txt',f'C={c}, P={p}\n파일 검수만 수행. 이미지 내용·출처·게시 권리 및 본문 사실관계는 별도 검증 필요.\n'.encode('utf-8-sig'))
        if history is not None: z.writestr(prefix+'08_이미지시도로그.txt',json.dumps(history,ensure_ascii=False,indent=2).encode('utf-8-sig'))
    blob=out.getvalue()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.testzip() is not None: raise ValueError('ZIP integrity error')
        for k,data in files.items():
            if z.read(prefix+path(k))!=data: raise ValueError('ZIP image mismatch')
    return blob,c,p
