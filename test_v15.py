"""Stage 3 regression and fallback tests using fake APIs and synthetic JPGs."""
from datetime import datetime, timezone, timedelta
import pytest
from hybrid import hybrid_search, collect_fallback, image_key
from collector import SourceHTTPError, path
from test_v11 import make, img

DAY=datetime.now(timezone(timedelta(hours=9))).date().isoformat()

def row(url,provider,status='within_window_hint',age=4,**kw):
    return dict(url=url,provider=provider,source_page='https://commons.wikimedia.org/wiki/File:Test.jpg',recency_status=status,age_days_hint=age,download_host_allowed=True,date_hint='2026-12-08' if age is not None else '',license='TEST',**kw)

class Search:
    def __init__(self,values): self.values=values; self.calls=[]
    def search(self,q,p,l,d):
        self.calls.append(p); r=self.values[p]
        if isinstance(r,Exception): raise r
        return {'status':'candidates_found' if r else 'no_candidates','candidates':r}

def test_merge_tracking_and_source_records():
    a='https://upload.wikimedia.org/wikipedia/commons/a/a1/Foo.jpg'
    w=row(a+'?utm_source=commons.wikimedia.org','wikimedia')
    o=row(a,'openverse','unknown_or_invalid',None)
    s=Search({'wikimedia':[w],'openverse':[o,row('https://other.example/old.jpg','openverse','outside_window_hint',100)]})
    r=hybrid_search(s,'actor'); assert r['raw_candidate_count']==3 and r['unique_candidate_count']==2 and r['duplicates_removed']==1
    assert r['recent_allowed_hint_count']==1 and not r['minimum_recent_candidate_count_met']
    assert r['candidates'][0]['providers']==['openverse','wikimedia'] and len(r['candidates'][0]['source_records'])==2
    assert r['candidates'][0]['url']==w['url']
    assert image_key(a+'?width=300')!=image_key(a+'?width=400')

def test_provider_failure_and_both_fail():
    s=Search({'wikimedia':SourceHTTPError(429,900),'openverse':[row('https://other.example/1.jpg','openverse','unknown_or_invalid',None)]})
    r=hybrid_search(s,'actor'); assert r['status']=='partial' and r['candidate_count']==1 and not r['recent_metadata_hint_count']
    assert s.calls==['wikimedia','openverse']
    s=Search({'wikimedia':ValueError('blocked'),'openverse':ValueError('blocked')})
    assert hybrid_search(s,'actor')['status']=='error'

def test_conflicting_capture_dates_not_recent():
    a='https://other.example/a.jpg'; x=row(a,'wikimedia'); y=row(a,'openverse');y['date_hint']='2026-12-07'
    r=hybrid_search(Search({'wikimedia':[x],'openverse':[y]}),'actor'); assert not r['recent_metadata_hint_count']

def candidate(n,host='allowed.example',**kw):
    return dict(url=f'https://{host}/{n}.png',source_page=f'https://{host}/source',rights_evidence='SYNTHETIC TEST ONLY',capture_date=DAY,event_evidence='SYNTHETIC TEST EVENT',**kw)

def test_fallback_429_different_host_and_zip():
    calls=[]
    def fetch(u,a,d):
        calls.append(u)
        if 'allowed.example/2' in u: raise SourceHTTPError(429,900)
        return img(int(u.rsplit('/',1)[-1].split('.')[0]))
    m,c=make(fetch)
    pool=[candidate(1),candidate(2),candidate(3)]+[candidate(i,'other.example') for i in range(4,9)]
    r=collect_fallback(m,pool,6,authorized_sources=True)
    assert r['saved']==6 and r['status']=='target_reached' and len(calls)==7
    assert any(x.get('reason')=='host_cooldown' for x in r['fallback_log']) and not any('/3.png' in u for u in calls)
    assert r['rows'][1]['attempts_used']==2 and r['rows'][1]['capture_date']==DAY
    a='\n'.join(f'[이미지 C{i:02d} — {path(f"C{i:02d}")}]' for i in range(1,7))
    assert m.finalize(r['job_id'],a,'test','synthetic')['article_included']

def test_403_host_stops_and_fallback():
    calls=[]
    def fetch(u,a,d):
        calls.append(u)
        if 'allowed.example' in u: raise SourceHTTPError(403)
        return img(int(u.rsplit('/',1)[-1].split('.')[0]))
    m,c=make(fetch)
    r=collect_fallback(m,[candidate(1),candidate(2),candidate(3,'unlisted.example')]+[candidate(i,'other.example') for i in range(4,10)],6,authorized_sources=True)
    assert r['saved']==6 and sum('allowed.example' in u for u in calls)==1
    assert m.cooldowns['allowed.example']>c() and any(x.get('reason')=='host_not_allowed' for x in r['fallback_log'])

def test_no_permission_or_bad_date_no_requests():
    calls=[];m,c=make(lambda *a:calls.append(a))
    with pytest.raises(ValueError):collect_fallback(m,[candidate(1)],6)
    x=candidate(1);x['rights_evidence']=''
    with pytest.raises(ValueError):collect_fallback(m,[x],6,authorized_sources=True)
    x=candidate(1);x['capture_date']='2019-01-01'
    with pytest.raises(ValueError):collect_fallback(m,[x],6,authorized_sources=True)
    assert not calls and not m.jobs

def test_cap_no_new_jobs_no_overwrite():
    calls=[]
    def fetch(u,a,d):
        calls.append(u)
        if u.endswith('/1.png'):return img(1)
        raise SourceHTTPError(500)
    m,c=make(fetch)
    r=collect_fallback(m,[candidate(i) for i in range(1,7)],6,authorized_sources=True)
    assert r['saved']==1 and r['stop_reason']=='slot_attempt_limit' and len(calls)==3
    tok=r['job_id']; first=m.get(tok)['files']['C01']
    r=collect_fallback(m,[candidate(8,'other.example')],6,tok,True)
    assert r['saved']==1 and len(calls)==3 and len(m.jobs)==1 and m.get(tok)['files']['C01']==first

def test_global_time_budget_and_resume():
    calls=[];m,c=make(None)
    def fetch(u,a,d):
        calls.append((u,d));c.sleep(12)
        return img(int(u.rsplit('/',1)[-1].split('.')[0]))
    m.fetcher=fetch
    r=collect_fallback(m,[candidate(i) for i in range(1,8)],6,authorized_sources=True)
    assert r['saved']==4 and r['stop_reason']=='time_budget' and len({d for _,d in calls})==1
    r=collect_fallback(m,[candidate(i) for i in range(1,8)],6,r['job_id'],True)
    assert r['saved']==6 and len(calls)==6

def test_resume_rejects_unreviewed_old_job():
    m,c=make(lambda *a:img(1))
    r=m.collect([{'id':'C01','url':'https://allowed.example/1.png','source_page':'https://allowed.example/source'}],authorized_sources=True)
    with pytest.raises(ValueError,match='lack current review evidence'):
        collect_fallback(m,[candidate(2)],6,r['job_id'],True)
    assert m.get(r['job_id'])['files']['C01']
