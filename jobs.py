"""Bounded, resumable image collection. No request-limit or access-control bypass."""
import math, re, secrets, time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
from collector import ID, MAX_TOTAL, SourceHTTPError, parse_url, fetch, jpg, path, build_zip

TTL = 1800
MAX_JOBS = 2
MAX_ATTEMPTS = 2  # per image slot, actual network attempts only
HOST_INTERVAL = 3
BATCH_BUDGET = 45

class JobManager:
    """Caller serializes mutations with a lock. Clock/fetch injection for offline tests."""
    def __init__(self, allowed, base, fetcher=fetch, clock=time.monotonic, sleep=time.sleep):
        self.allowed, self.base, self.fetcher = set(allowed), base, fetcher
        self.clock, self.sleep = clock, sleep
        self.jobs, self.cooldowns, self.next_request = {}, {}, {}

    def prune(self):
        now=self.clock()
        for k in list(self.jobs):
            if now >= self.jobs[k]['expires']: del self.jobs[k]
        for d in (self.cooldowns,self.next_request):
            for k in list(d):
                if now >= d[k]: del d[k]

    def get(self, token):
        self.prune()
        if token not in self.jobs: raise ValueError('Job missing or expired')
        return self.jobs[token]

    def _summary(self, token, job):
        c=sum(i.startswith('C') for i in job['files']); p=len(job['files'])-c
        rows=[]
        for ident,row in sorted(job['rows'].items()):
            item=dict(row)
            item['attempts_used']=job['attempts'].get(ident,0)
            if row['status']=='saved':
                item['image_url']=f'{self.base}/image/{token}/{ident}.jpg'
            else:
                try: host=urlsplit(row.get('url','')).hostname or ''
                except ValueError: host=''
                delay=max(0,math.ceil(self.cooldowns.get(host,0)-self.clock()))
                if delay: item['retry_after_seconds']=delay
            rows.append(item)
        return {'status':'collected' if rows and all(x['status']=='saved' for x in rows) else 'partial' if c+p else 'not_collected',
                'job_id':token,'saved':c+p,'celebrity_files':c,'product_files':p,
                'minimum_file_count_met':c>=3 and p>=2,'target_file_count_met':c>=5 and p>=2,
                'rows':rows,'expires_in_seconds':max(0,math.floor(job['expires']-self.clock())),
                'note':'Reuse job_id for missing IDs only. Counts are technical, not product or rights verification.'}

    def collect(self, items, job_id='', authorized_sources=False):
        if not authorized_sources: raise ValueError('Confirm permission to collect/use images first')
        if not self.base: raise ValueError('RENDER_EXTERNAL_URL missing')
        if not 1<=len(items)<=8: raise ValueError('1 to 8 images required')
        # Validate IDs before changing any job. A denied host is reported per item, not fetched.
        seen=set()
        for it in items:
            ident=it.get('id','')
            if not isinstance(ident,str) or not ID.fullmatch(ident) or ident in seen:
                raise ValueError('Unique IDs C01-C05/P01-P03 required')
            seen.add(ident)
            if any(not isinstance(it.get(k,''),str) or len(it.get(k,''))>2048 for k in ('url','source_page','license','credit','rights_evidence')):
                raise ValueError('Item text fields must be strings of at most 2048 characters')
        self.prune()
        if job_id:
            job=self.get(job_id); token=job_id
        else:
            if len(self.jobs)>=MAX_JOBS: raise ValueError('Active job limit reached; download and explicitly release a finished job')
            token=secrets.token_urlsafe(32)
            job={'files':{},'rows':{},'history':[],'attempts':{},'blocked_urls':set(), 'blob':None,'expires':self.clock()+TTL}
            self.jobs[token]=job
        deadline=self.clock()+BATCH_BUDGET
        hashes={row['pixel_hash'] for row in job['rows'].values() if row['status']=='saved'}
        total=sum(map(len,job['files'].values()))
        for it in items:
            ident=it['id']; url=it.get('url',''); source=it.get('source_page','')
            if ident in job['files']:
                continue # never overwrite or re-download successful slots
            row={'id':ident,'url':url,'source_page':source,**{k:it[k] for k in ('license','credit','rights_evidence') if it.get(k)}}
            attempted=False
            try:
                if not isinstance(source,str) or not source.startswith('https://') or len(source)>2048 or any(ord(c)<32 for c in source): raise ValueError('Source page required')
                host=parse_url(url,self.allowed).hostname
                if job['attempts'].get(ident,0)>=MAX_ATTEMPTS:
                    row.update(status='failed',error='Network attempt budget exhausted',retryable=False)
                elif (ident,url) in job['blocked_urls']:
                    row.update(status='failed',error='Previous non-retryable failure for this URL; use a separately verified allowed source',retryable=False)
                elif self.clock()<self.cooldowns.get(host,0):
                    row.update(status='deferred',error='Source cooldown; no network request made',retryable=True)
                else:
                    delay=max(0,self.next_request.get(host,0)-self.clock())
                    if self.clock()+delay>=deadline:
                        row.update(status='deferred',error='Batch time limit; no network request made',retryable=True)
                    else:
                        if delay: self.sleep(delay)
                        attempted=True
                        job['attempts'][ident]=job['attempts'].get(ident,0)+1
                        self.next_request[host]=self.clock()+HOST_INTERVAL
                        data,meta=jpg(self.fetcher(url,self.allowed,deadline))
                        if meta['pixel_hash'] in hashes: raise ValueError('Exact decoded-pixel duplicate')
                        if total+len(data)>MAX_TOTAL: raise ValueError('Total JPEG size limit')
                        hashes.add(meta['pixel_hash']); total+=len(data); job['files'][ident]=data; job['blob']=None
                        row.update(status='saved',path=path(ident),**meta)
            except SourceHTTPError as e:
                retryable=e.status in (429,500,502,503,504)
                if e.status in (429,503):
                    # Respect Retry-After, never retry during cooldown, even in another job.
                    wait=max(e.retry_after or 0,60 if e.status==429 else 30)
                    self.cooldowns[host]=max(self.cooldowns.get(host,0),self.clock()+wait)
                if not retryable: job['blocked_urls'].add((ident,url))
                row.update(status='failed',http_status=e.status,error=str(e),retryable=retryable and job['attempts'].get(ident,0)<MAX_ATTEMPTS)
            except Exception as e:
                retryable=isinstance(e,(OSError,TimeoutError)) and job['attempts'].get(ident,0)<MAX_ATTEMPTS
                if attempted and not retryable: job['blocked_urls'].add((ident,url))
                row.update(status='failed',error=type(e).__name__+': '+str(e)[:180],retryable=retryable)
            # Bound history for malformed repeated calls, retain all network attempts.
            row['network_attempted']=attempted
            job['rows'][ident]=row
            if attempted or len(job['history'])<48: job['history'].append(dict(row))
        job['expires']=self.clock()+TTL
        return self._summary(token,job)

    def release(self, token):
        self.get(token); del self.jobs[token]
        return {'status':'released','note':'The job and its download/preview URLs are now invalid.'}

    def finalize(self, token, article='', keywords='', verification='', subject='', verified_products=None):
        job=self.get(token); files=job['files']; rows=job['rows']
        if not files: raise ValueError('No real images')
        c=sum(k.startswith('C') for k in files); p=len(files)-c
        evidence_count=0
        if article:
            if c<3 or p<2: raise ValueError('Publication draft requires at least 3 C and 2 P JPGs; export photo-only ZIP instead')
            if set(files)!={f'C{i:02d}' for i in range(1,c+1)}|{f'P{i:02d}' for i in range(1,p+1)}: raise ValueError('Final image IDs must be consecutive')
            if not verification.strip(): raise ValueError('Product cross-verification log required')
            products=verified_products or []
            seen=set(); covered=set()
            for item in products:
                iid=item.get('image_id',''); name=item.get('product_name','').strip(); color=item.get('color','').strip()
                official=item.get('official_url',''); wearing=item.get('wearing_evidence_url','')
                if iid not in files or not iid.startswith('P') or iid in covered or not name or not color or not official.startswith('https://') or not wearing.startswith('https://'):
                    raise ValueError('Every product photo needs unique ID, name, color, official URL and wearing evidence URL')
                covered.add(iid); seen.add(name.casefold())
            if covered!={k for k in files if k.startswith('P')} or len(seen)<2:
                raise ValueError('Two distinct editor-verified products and evidence for all product photos required')
            evidence_count=len(seen)
        clean=re.sub(r'[^\w .-]+','_',subject.strip(),flags=re.UNICODE).strip(' ._-')[:70] or '이미지수집_테스트'
        stamp=datetime.now(timezone(timedelta(hours=9))).strftime('%Y%m%d_%H%M')
        prefix=f'{stamp}_연예패션/01_{clean}/'
        if article:
            import json
            verification+='\n\n편집자 제출 제품 근거 (서버는 진위 판정하지 않음)\n'+json.dumps(verified_products,ensure_ascii=False,indent=2)
        blob,_,_=build_zip(files,list(rows.values()),article,keywords,verification,prefix=prefix,history=job['history'])
        job['blob']=blob; job['expires']=self.clock()+TTL
        return {'status':'zip_ready','celebrity_files':c,'product_files':p,'zip_bytes':len(blob),
                'article_included':bool(article),'minimum_file_count_met':c>=3 and p>=2,
                'target_file_count_met':c>=5 and p>=2,'zip_integrity_verified':True,'actual_jpg_paths':[prefix+path(k) for k in sorted(files)],'zip_sha256':__import__('hashlib').sha256(blob).hexdigest(),
                'editor_evidence_count':evidence_count,'download_url':f'{self.base}/download/{token}.zip',
                'expires_in_seconds':TTL,'note':'ZIP structure and evidence fields validated; visual match, source rights and truth require independent editor review. No automatic publication PASS.'}
