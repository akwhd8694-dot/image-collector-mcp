"""Bounded multi-provider search and approved-candidate fallback. No access bypass."""
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, unquote, quote
from collector import parse_url
from jobs import MIN_C, TARGET_C, MAX_C, MAX_ATTEMPTS, BATCH_BUDGET
from image_search import iso_day
from datetime import datetime, timezone, timedelta

MAX_POOL = 30


def recent_date(value):
    day=iso_day(value)
    return bool(day and len(value)==10 and 0<=(datetime.now(timezone(timedelta(hours=9))).date()-day).days<=30)


def image_key(url):
    """Merge Wikimedia tracking variants only; never change actual download URL."""
    u = urlsplit(url)
    if u.hostname == 'upload.wikimedia.org':
        # Commons API appends tracking parameters. Preserve all functional parameters.
        q = [(k,v) for k,v in parse_qsl(u.query, keep_blank_values=True)
             if k not in ('utm_source','utm_campaign','utm_content','utm_medium','utm_term')]
        return urlunsplit(('https',u.hostname,quote(unquote(u.path),safe='/'),urlencode(q),''))
    return url


def hybrid_search(search, query, limit=30, max_age_days=30):
    if not isinstance(query,str) or not query.strip() or len(query)>120 or any(ord(c)<32 for c in query):
        raise ValueError('query must be 1–120 characters')
    if not 1<=limit<=MAX_POOL or not 1<=max_age_days<=365:
        raise ValueError('limit 1–30, max_age_days 1–365')
    groups = {}; reports = []
    for provider in ('wikimedia','openverse'):
        try:
            result = search.search(query,provider,limit,max_age_days)
            rows = result['candidates']
            reports.append({'provider':provider,'status':result['status'],'candidate_count':len(rows),'cached':result.get('cached',False)})
            for row in rows:
                key=image_key(row['url'])
                groups.setdefault(key,[]).append(dict(row))
        except Exception as e:
            reports.append({'provider':provider,'status':'error','error':type(e).__name__+': '+str(e)[:180]})
    rank={'within_window_hint':0,'unknown_or_invalid':1,'outside_window_hint':2}
    def order(r):
        return (rank.get(r.get('recency_status'),1), not r.get('download_host_allowed',False),r.get('age_days_hint') if r.get('age_days_hint') is not None else 999999)
    rows=[]
    for variants in groups.values():
        best=dict(min(variants,key=order))
        best['providers']=sorted({r['provider'] for r in variants})
        # Keep conflicting license/credit/date records visible; do not select a license as permission.
        best['source_records']=[{k:r.get(k) for k in ('provider','url','source_page','creator','license','license_url','date_hint','date_basis','upload_or_index_date')} for r in variants]
        # Conflicting capture days are unresolved, not recent.
        days={r['date_hint'][:10] for r in variants if r.get('date_hint') and r.get('recency_status')!='unknown_or_invalid'}
        if len(days)>1:
            best.update(recency_status='unknown_or_invalid',age_days_hint=None,date_hint='',date_basis='Conflicting source dates; review required')
        best['editor_review_required']=True
        rows.append(best)
    rows.sort(key=order)
    selected=rows[:limit]; success=sum(r['status']!='error' for r in reports)
    return {'status':('error' if not success else 'partial' if success<len(reports) else 'candidates_found' if selected else 'no_candidates'),
            'query':query.strip(),'providers':reports,'raw_candidate_count':sum(r.get('candidate_count',0) for r in reports),'unique_candidate_count':len(rows),
            'duplicates_removed':sum(len(v)-1 for v in groups.values()),'candidate_count':len(selected),
            'recent_metadata_hint_count':sum(r['recency_status']=='within_window_hint' for r in selected),
            'recent_allowed_hint_count':sum(r['recency_status']=='within_window_hint' and r['download_host_allowed'] for r in selected),
            'minimum_recent_candidate_count_met':sum(r['recency_status']=='within_window_hint' and r['download_host_allowed'] for r in selected)>=MIN_C,
            'candidates':selected,'note':'Search only; duplicate URL normalization is not perceptual deduplication. Metadata hints and counts do not verify event, date or rights. No downloads or automatic allowlist additions.'}


def collect_fallback(manager, candidates, target=TARGET_C, job_id='', authorized_sources=False):
    """Fill consecutive C slots from a reviewed pool, retaining per-slot attempt cap.
    Never retry denied URL, rotate blocked hosts, or create extra jobs to reset limits.
    A slot with exhausted network attempts ends this operation; cannot be skipped.
    """
    if not authorized_sources: raise ValueError('Confirm permission to collect/use every submitted image first')
    if type(target) is not int or not MIN_C<=target<=MAX_C: raise ValueError(f'target must be {MIN_C}–{MAX_C}')
    if not 1<=len(candidates)<=MAX_POOL: raise ValueError('1–30 reviewed candidates required')
    # Validate entire pool before any network call. Only approved images, no raw search outputs.
    clean=[]; seen=set()
    for it in candidates:
        if any(not isinstance(it.get(k,''),str) or len(it.get(k,''))>2048 for k in ('url','source_page','license','credit','rights_evidence','capture_date','event_evidence')):
            raise ValueError('Candidate fields must be strings of at most 2048 characters')
        if not all(it.get(k,'').strip() for k in ('url','source_page','rights_evidence','capture_date','event_evidence')):
            raise ValueError('Each reviewed candidate requires URL, source page, rights evidence, capture date and event evidence')
        if not recent_date(it['capture_date']): raise ValueError('Fallback pool requires YYYY-MM-DD capture dates within the last 30 days')
        p=urlsplit(it['source_page']); parse_url(it['source_page'],{p.hostname})
        # Source URL syntax is validated; actual download uses manager's allowlist.
        u=urlsplit(it['url']); parse_url(it['url'],{u.hostname})
        key=image_key(it['url'])
        if key not in seen: seen.add(key); clean.append((key,it))
    m=manager; m.prune(); deadline=m.clock()+BATCH_BUDGET
    token=job_id; job=m.get(token) if token else None
    existing=set(job['files']) if job else set()
    if any(i.startswith('P') for i in existing): raise ValueError('Use celebrity-only job for fallback')
    if any(int(i[1:])>target for i in existing): raise ValueError('target cannot be below existing image IDs')
    if job and any(not recent_date(job['rows'][i].get('capture_date','')) or not job['rows'][i].get('event_evidence') or not job['rows'][i].get('rights_evidence') for i in existing):
        raise ValueError('Existing files lack current review evidence; use the original job separately')
    # Previously requested URLs cannot be re-used automatically, even on a new slot.
    used={image_key(r['url']) for r in job['history'] if r.get('network_attempted') and r.get('url')} if job else set()
    logs=[]; stop='candidate_pool_exhausted'; blocked_hosts=set(); summary=None
    for key,it in clean:
        if m.clock()>=deadline: stop='time_budget'; break
        if job: existing=set(job['files'])
        missing=next((f'C{i:02d}' for i in range(1,target+1) if f'C{i:02d}' not in existing),None)
        if missing is None: stop='target_reached'; break
        if job and job['attempts'].get(missing,0)>=MAX_ATTEMPTS: stop='slot_attempt_limit'; break
        host=urlsplit(it['url']).hostname
        reason= ('already_attempted_url' if key in used else 'host_not_allowed' if host not in m.allowed else 'host_access_denied' if host in blocked_hosts else 'host_cooldown' if m.clock()<m.cooldowns.get(host,0) else '')
        if reason:
            logs.append({'id':missing,'url':it['url'],'status':'skipped','reason':reason,'network_attempted':False}); continue
        payload={k:it[k] for k in ('url','source_page','license','credit','rights_evidence','capture_date','event_evidence') if k in it};payload['id']=missing
        summary=m.collect([payload],token,True,deadline=deadline)
        token=summary['job_id']; job=m.get(token)
        row=next(r for r in summary['rows'] if r['id']==missing)
        logs.append(dict(row))
        if row.get('network_attempted'): used.add(key)
        if row.get('http_status') in (401,403,451):
            blocked_hosts.add(host)
            # Respect denial across later operations as well.
            m.cooldowns[host]=max(m.cooldowns.get(host,0),m.clock()+1800)
        if len(job['files'])>=target: stop='target_reached'; break
    if job:
        summary=m._summary(token,job)
    else:
        summary={'job_id':'','saved':0,'celebrity_files':0,'product_files':0,'minimum_file_count_met':False,'target_file_count_met':False,'rows':[]}
    if summary['celebrity_files']>=target: stop='target_reached'
    summary.update(status='target_reached' if summary['celebrity_files']>=target else 'partial' if summary['saved'] else 'not_collected',requested_target=target,stop_reason=stop,fallback_log=logs,
                   note='Reviewed candidates only. Existing files and attempt limits preserved. No same-host cooldown bypass; no automatic publication PASS.')
    return summary
