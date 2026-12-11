"""Bounded download/ZIP helpers for explicitly approved public HTTPS sources."""
import hashlib, http.client, io, ipaddress, re, socket, ssl, time, zipfile
from urllib.parse import urlsplit
from PIL import Image, ImageOps

MAX_BYTES = 5 * 1024 * 1024
MAX_TOTAL = 20 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 12_000_000
ID = re.compile(r'(?:C0[1-5]|P0[1-3])\Z')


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


def fetch(url, allowed, deadline):
    u = parse_url(url, allowed)
    ips = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in ips):
        raise ValueError('Non-public DNS address rejected')
    ip = next((x for x in ips if ':' not in x),ips[0])
    conn = PinnedHTTPS(u.hostname,ip)
    try:
        conn.request('GET', (u.path or '/') + ('?' + u.query if u.query else ''), headers={'User-Agent':'PersonalImageCollector/1.0','Accept':'image/jpeg,image/png,image/webp','Accept-Encoding':'identity'})
        r = conn.getresponse()
        if r.status != 200: raise ValueError(f'HTTP {r.status}; no redirect or access restriction bypass')
        if r.getheader('Content-Type','').split(';')[0].lower().strip() not in ('image/jpeg','image/png','image/webp'):
            raise ValueError('Unsupported image content type')
        if int(r.getheader('Content-Length','0')) > MAX_BYTES: raise ValueError('File exceeds size limit')
        data = bytearray()
        while True:
            if time.monotonic()>deadline: raise TimeoutError('Batch time limit')
            chunk = r.read1(65536)
            if not chunk: break
            data.extend(chunk)
            if len(data)>MAX_BYTES: raise ValueError('File exceeds size limit')
        return bytes(data)
    finally:
        conn.close()


def jpg(raw):
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>12_000_000 or getattr(im,'n_frames',1)!=1: raise ValueError('Unsupported or oversized image')
        im.verify()
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        oriented = ImageOps.exif_transpose(im)
        rgb = Image.new('RGB',oriented.size,'white')
        rgba = oriented.convert('RGBA'); rgb.paste(rgba,mask=rgba.getchannel('A'))
        pixel_hash = hashlib.sha256(str(rgb.size).encode()+rgb.tobytes()).hexdigest()
        if im.format=='JPEG': data=raw
        else:
            out=io.BytesIO(); rgb.save(out,'JPEG',quality=95); data=out.getvalue()
    if len(data)>MAX_BYTES: raise ValueError('Converted JPEG exceeds size limit')
    with Image.open(io.BytesIO(data)) as check:
        check.load()
        if check.format!='JPEG': raise ValueError('Not JPEG')
        w,h=check.size
    return data, {'width':w,'height':h,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'pixel_hash':pixel_hash}


def collect(items,allowed,fetcher=fetch):
    if not 1<=len(items)<=8: raise ValueError('1 to 8 images required')
    seen=set(); hashes=set(); files={}; rows=[]; total=0; deadline=time.monotonic()+50
    for it in items:
        ident=it.get('id',''); url=it.get('url',''); source=it.get('source_page','')
        if not ID.fullmatch(ident) or ident in seen: raise ValueError('Unique IDs C01-C05/P01-P03 required')
        seen.add(ident)
        try:
            if not isinstance(source,str) or not source.startswith('https://') or len(source)>2048 or any(ord(c)<32 for c in source): raise ValueError('Source page required')
            if time.monotonic()>deadline: raise TimeoutError('Batch time limit')
            parse_url(url,allowed)
            data,meta=jpg(fetcher(url,allowed,deadline))
            if meta['pixel_hash'] in hashes: raise ValueError('Exact decoded-pixel duplicate')
            if total+len(data)>MAX_TOTAL: raise ValueError('Total JPEG size limit')
            hashes.add(meta['pixel_hash']); total+=len(data); files[ident]=data
            rows.append({'id':ident,'status':'saved','url':url,'source_page':source,'path':path(ident),**meta})
        except Exception as e:
            rows.append({'id':ident,'status':'failed','url':url,'source_page':source,'error':type(e).__name__+': '+str(e)[:180]})
    return files,rows


def path(ident): return ('05_연예인사진/' if ident.startswith('C') else '06_제품사진/')+ident+'.jpg'


def build_zip(files,rows,article='',keywords='',verification=''):
    import json
    if not files: raise ValueError('No real images')
    texts={'01_블로그원고.txt':article,'02_키워드분석.txt':keywords,'03_제품검증로그.txt':verification}
    if any(len(t)>30000 for t in texts.values()): raise ValueError('Text too long')
    c=sum(k.startswith('C') for k in files); p=len(files)-c
    if article:
        expected=set(files); markers=re.findall(r'\[이미지 ([CP]0[1-5]) — ([^\]\r\n]+)\]',article)
        if {k for k,v in markers}!=expected or len(markers)!=len(expected) or any(v!=path(k) for k,v in markers): raise ValueError('Article image ID/path mapping mismatch')
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for k,data in files.items(): z.writestr(path(k),data)
        for name,t in texts.items():
            if t: z.writestr(name,t.encode('utf-8-sig'))
        z.writestr('04_이미지목록_출처.txt',json.dumps(rows,ensure_ascii=False,indent=2).encode('utf-8-sig'))
        z.writestr('00_검수결과.txt',f'C={c}, P={p}\n파일 검수만 수행. 착용 제품 일치 및 게시 권리는 별도 검증 필요.\n'.encode('utf-8-sig'))
    blob=out.getvalue()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.testzip() is not None: raise ValueError('ZIP integrity error')
        for k,data in files.items():
            if z.read(path(k))!=data: raise ValueError('ZIP image mismatch')
    return blob,c,p
