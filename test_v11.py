"""Offline tests using synthetic images and a fake clock; no external image access."""
import io, zipfile
from PIL import Image
from collector import SourceHTTPError, path
from jobs import JobManager

class Clock:
    def __init__(self): self.t=100
    def __call__(self): return self.t
    def sleep(self,s): self.t+=s

def img(n):
    b=io.BytesIO(); Image.new('RGB',(32,24),(n,2*n,3*n)).save(b,'PNG'); return b.getvalue()

def it(id,n,host='allowed.example'):
    return {'id':id,'url':f'https://{host}/{n}.png','source_page':f'https://{host}/source','license':'TEST ONLY'}

def make(fetch):
    c=Clock(); return JobManager({'allowed.example','other.example'},'https://test.example',fetch,c,c.sleep),c

def test_429_and_resume_and_job_isolation():
    called=[]; failed=set()
    def fetch(u,a,d):
        called.append(u)
        if u.endswith('/2.png') and u not in failed:
            failed.add(u); raise SourceHTTPError(429,120)
        return img(int(u.rsplit('/',1)[1].split('.')[0]))
    m,c=make(fetch)
    r=m.collect([it('C01',1),it('C02',2),it('C03',3)],authorized_sources=True)
    assert r['saved']==1 and r['rows'][1]['http_status']==429 and r['rows'][2]['status']=='deferred'
    assert len(called)==2 and r['rows'][2]['attempts_used']==0
    tok=r['job_id']; first=m.get(tok)['files']['C01']
    r=m.collect([it('C01',4),it('C02',2),it('C03',3)],tok,True)
    assert len(called)==2 and r['saved']==1
    # Another independent job uses a different allowed source, not to bypass same-host restriction.
    other=m.collect([it('C01',9,'other.example')],authorized_sources=True)
    assert other['saved']==1 and m.get(tok)['files']['C01']==first
    c.sleep(120)
    r=m.collect([it('C02',2),it('C03',3)],tok,True)
    assert r['saved']==3 and r['rows'][1]['attempts_used']==2 and r['rows'][2]['attempts_used']==1
    assert m.get(tok)['files']['C01']==first
    assert m.get(other['job_id'])['files']

def test_duplicate_denied_hosts_and_no_permission():
    calls=[]
    def fetch(u,a,d): calls.append(u); return img(1)
    m,c=make(fetch)
    try: m.collect([it('C01',1)])
    except ValueError: pass
    else: raise AssertionError('permission guard failed')
    r=m.collect([it('C01',1),it('C02',2),it('P01',3,'denied.example')],authorized_sources=True)
    assert r['saved']==1 and 'duplicate' in r['rows'][1]['error'] and len(calls)==2
    assert not r['rows'][2]['network_attempted']

def test_zip_count_evidence_mapping_and_integrity():
    def fetch(u,a,d): return img(int(u.rsplit('/',1)[1].split('.')[0]))
    m,c=make(fetch)
    ids=[f'C{i:02d}' for i in range(1,4)]
    r=m.collect([it(k,i+1) for i,k in enumerate(ids[:2])],authorized_sources=True); tok=r['job_id']
    try: m.finalize(tok,article='incomplete')
    except ValueError: pass
    else: raise AssertionError('count guard failed')
    partial=m.finalize(tok); assert not partial['minimum_file_count_met']
    r=m.collect([it('C03',3)],tok,True); assert r['saved']==3
    article='\n\n'.join(f'[이미지 {k} — {path(k)}]' for k in ids)
    for bad_article in (article+'\n'+article,article.replace(path('C03'),'wrong.jpg'),article.replace('[이미지 C03','[이미지 C02')):
        try: m.finalize(tok,bad_article,keywords='TEST',verification='TEST')
        except ValueError: pass
        else: raise AssertionError('mapping guard failed')
    r=m.finalize(tok,article,'test keywords','synthetic test only','테스트_주제')
    assert r['minimum_file_count_met'] and r['article_included'] and r['editor_evidence_count']==0
    with zipfile.ZipFile(io.BytesIO(m.get(tok)['blob'])) as z:
        assert z.testzip() is None and len([x for x in z.namelist() if x.endswith('.jpg')])==3
        for k,v in m.get(tok)['files'].items():
            name=next(x for x in z.namelist() if x.endswith('/'+path(k))); assert z.read(name)==v
            with Image.open(io.BytesIO(z.read(name))) as im: im.load(); assert im.format=='JPEG'
        assert any(x.endswith('/01_블로그원고.txt') for x in z.namelist())
    assert m.release(tok)['status']=='released'

def test_no_retry_after_403_and_attempt_cap():
    calls=[]
    def fetch(u,a,d):
        calls.append(u)
        if u.endswith('/1.png'): raise SourceHTTPError(403)
        raise SourceHTTPError(500)
    m,c=make(fetch)
    r=m.collect([it('C01',1),it('C02',2)],authorized_sources=True); tok=r['job_id']
    m.collect([it('C01',1),it('C02',2)],tok,True)
    m.collect([it('C02',2)],tok,True)
    assert len(calls)==3
