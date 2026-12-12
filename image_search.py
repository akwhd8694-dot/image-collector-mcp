"""Search-only integration with fixed public APIs; results are unverified candidates."""
import json, math, re
from datetime import date, datetime, timedelta, timezone
from html import unescape
from urllib.parse import urlencode, urlsplit
from collector import fetch_public, parse_url, SourceHTTPError

ENDPOINTS={'wikimedia':'https://commons.wikimedia.org/w/api.php', 'openverse':'https://api.openverse.org/v1/images/'}
MAX_RESPONSE=2*1024*1024


def plain(value, limit=500):
    if not isinstance(value,str): return ''
    return ' '.join(unescape(re.sub(r'<[^>]*>',' ',value)).split())[:limit]


def metadata(info,key):
    value=info.get('extmetadata',{}).get(key,{})
    return plain(value.get('value','')) if isinstance(value,dict) else ''


def iso_day(s):
    # No guessing: require a full, unambiguous ISO calendar date.
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?',s): return None
    try: return date.fromisoformat(s[:10])
    except ValueError: return None


def valid_url(s):
    try:
        u=urlsplit(s); parse_url(s,{u.hostname}); return s
    except (ValueError, TypeError, AttributeError): return ''


def normalize(provider,payload,allowed,days,today):
    result=[]; seen=set()
    if provider=='wikimedia':
        if 'error' in payload: raise ValueError('Wikimedia API returned an error')
        pages=payload.get('query',{}).get('pages',[])
        if isinstance(pages,dict): pages=list(pages.values())
        for page in pages:
            info=(page.get('imageinfo') or [{}])[0]
            if info.get('mime') not in ('image/jpeg','image/png','image/webp'): continue
            result.append({'title':plain(page.get('title')), 'url':info.get('url',''), 'source_page':info.get('descriptionurl',''), 'creator':metadata(info,'Artist'), 'license':metadata(info,'LicenseShortName'), 'license_url':metadata(info,'LicenseUrl'), 'date_hint':metadata(info,'DateTimeOriginal'), 'date_basis':'Commons DateTimeOriginal (unverified creation-date metadata)', 'upload_or_index_date':plain(info.get('timestamp')), 'width':info.get('width'), 'height':info.get('height')})
    else:
        if 'results' not in payload: raise ValueError('Openverse API response missing results')
        for item in payload['results']:
            result.append({'title':plain(item.get('title')), 'url':item.get('url',''), 'source_page':item.get('foreign_landing_url',''), 'creator':plain(item.get('creator')), 'license':plain(item.get('license')), 'license_url':plain(item.get('license_url')), 'date_hint':'', 'date_basis':'No verified capture date in Openverse search response', 'upload_or_index_date':plain(item.get('indexed_on')), 'width':item.get('width'), 'height':item.get('height')})
    out=[]
    for row in result:
        u=valid_url(row['url']); p=valid_url(row['source_page'])
        if not u or not p or u in seen: continue
        seen.add(u); row.update(url=u,source_page=p,download_host_allowed=urlsplit(u).hostname in allowed,provider=provider)
        d=iso_day(row['date_hint']); age=(today-d).days if d else None
        row['age_days_hint']=age
        row['recency_status']='unknown_or_invalid' if age is None or age<0 else 'within_window_hint' if age<=days else 'outside_window_hint'
        row['editor_review_required']=True
        out.append(row)
    out.sort(key=lambda r:({'within_window_hint':0,'unknown_or_invalid':1,'outside_window_hint':2}[r['recency_status']], not r['download_host_allowed'], r['age_days_hint'] if r['age_days_hint'] is not None else 999999))
    return out


class PublicImageSearch:
    def __init__(self,manager,fetcher=fetch_public,today=None):
        self.manager=manager; self.fetcher=fetcher; self.today=today or (lambda:datetime.now(timezone(timedelta(hours=9))).date())
        self.cache={}
    def search(self,query,provider='wikimedia',limit=20,max_age_days=30):
        if provider not in ENDPOINTS: raise ValueError('provider must be wikimedia or openverse')
        if not isinstance(query,str) or not query.strip() or len(query)>120 or any(ord(c)<32 for c in query): raise ValueError('query must be 1–120 characters')
        if not 1<=limit<=30 or not 1<=max_age_days<=365: raise ValueError('limit 1–30, max_age_days 1–365')
        key=(provider,query.strip(),limit,max_age_days,self.today()); m=self.manager; m.prune(); now=m.clock()
        self.cache={k:v for k,v in self.cache.items() if v[0]>now}
        if key in self.cache: return dict(self.cache[key][1],cached=True)
        endpoint=ENDPOINTS[provider]; host=urlsplit(endpoint).hostname
        if now<m.cooldowns.get(host,0): raise ValueError(f'Host cooldown: {math.ceil(m.cooldowns[host]-now)} seconds; no request made')
        delay=max(0,m.next_request.get(host,0)-now)
        if delay>=15: raise ValueError('Host request interval; no request made')
        if delay: m.sleep(delay)
        if provider=='wikimedia':
            params={'action':'query','generator':'search','gsrnamespace':6,'gsrsearch':query.strip(),'gsrlimit':limit,'prop':'imageinfo','iiprop':'url|size|mime|timestamp|extmetadata','iiextmetadatafilter':'Artist|LicenseShortName|LicenseUrl|DateTimeOriginal','format':'json','formatversion':2,'maxlag':5}
        else:
            params={'q':query.strip(),'page_size':limit,'license_type':'commercial,modification'}
        url=endpoint+'?'+urlencode(params); m.next_request[host]=m.clock()+5
        try:
            raw=self.fetcher(url,{host},m.clock()+20,('application/json',),MAX_RESPONSE,'application/json')
            data=json.loads(raw)
        except SourceHTTPError as e:
            if e.status in (429,503,401,403,451):
                fallback=300 if e.status==429 else 120 if e.status==503 else 1800
                m.cooldowns[host]=max(m.cooldowns.get(host,0),m.clock()+max(e.retry_after or 0,fallback))
            raise
        if provider=='wikimedia' and isinstance(data.get('error'),dict) and data['error'].get('code')=='maxlag':
            m.cooldowns[host]=max(m.cooldowns.get(host,0),m.clock()+120)
            raise ValueError('Wikimedia maxlag; cooldown applied')
        rows=normalize(provider,data,m.allowed,max_age_days,self.today())
        result={'status':'candidates_found' if rows else 'no_candidates','provider':provider,'query':query.strip(),'candidate_count':len(rows),'recent_metadata_hint_count':sum(r['recency_status']=='within_window_hint' for r in rows),'allowed_host_count':sum(r['download_host_allowed'] for r in rows),'candidates':rows,'cached':False,'note':'Search only. Dates are unverified metadata; indexed/uploaded dates never count as capture dates. Verify identity, event, actual capture date, source rights and original page before collecting. No image download or automatic allowlist additions.'}
        if len(self.cache)>=24: self.cache.pop(next(iter(self.cache)))
        self.cache[key]=(m.clock()+300,result)
        return result
