"""New 3–4 celebrity-image policy. Synthetic JPGs, mocked network only."""
import io, zipfile, inspect
import pytest
from PIL import Image
from jobs import MIN_C, MAX_C, TARGET_C
from collector import path, ID, SourceHTTPError
from hybrid import collect_fallback, hybrid_search
from test_v11 import make, img, it
from test_v15 import candidate, Search, row

def fetch(u,a,d): return img(int(u.rsplit('/',1)[-1].split('.')[0]))
def markers(n): return '\n\n'.join(f'[이미지 C{i:02d} — {path(f"C{i:02d}")}]' for i in range(1,n+1))

@pytest.mark.parametrize('n',[1,2,3,4])
def test_completion_boundaries(n):
    m,c=make(fetch)
    r=collect_fallback(m,[candidate(i) for i in range(1,n+1)],authorized_sources=True)
    assert r['saved']==n and r['minimum_file_count_met']==(n>=3)
    assert r['target_file_count_met']==(n==4)
    assert r['requested_target']==4
    if n<3:
        with pytest.raises(ValueError,match='3–4'):m.finalize(r['job_id'],markers(n),'test','test')
        assert not m.finalize(r['job_id'])['article_included']
    else:
        z=m.finalize(r['job_id'],markers(n),'test','test')
        assert z['article_included'] and z['zip_integrity_verified'] and z['product_files']==0
        with zipfile.ZipFile(io.BytesIO(m.get(r['job_id'])['blob'])) as f:
            assert f.testzip() is None
            assert sum(x.endswith('.jpg') for x in f.namelist())==n
            for name in z['actual_jpg_paths']:
                with Image.open(io.BytesIO(f.read(name))) as image: image.load(); assert image.format=='JPEG'

@pytest.mark.parametrize('target',[2,5,6,8,10,3.5,True])
def test_invalid_target_no_requests(target):
    calls=[];m,c=make(lambda *a:calls.append(a))
    with pytest.raises(ValueError,match='target must be 3–4'):collect_fallback(m,[candidate(1)],target,authorized_sources=True)
    assert not calls and not m.jobs

def test_pool_overflow_stops_at_four():
    calls=[]
    def record(u,a,d): calls.append(u);return fetch(u,a,d)
    m,c=make(record);r=collect_fallback(m,[candidate(i) for i in range(1,9)],authorized_sources=True)
    assert r['saved']==4 and len(calls)==4 and r['stop_reason']=='target_reached'
    assert (MIN_C,TARGET_C,MAX_C)==(3,4,4)
    assert inspect.signature(collect_fallback).parameters['target'].default==4
    assert ID.fullmatch('C04') and not ID.fullmatch('C05')
    with pytest.raises(ValueError,match='C01-C04'):m.collect([it('C05',5)],r['job_id'],True)
    with pytest.raises(ValueError,match='1 to 4'):m.collect([it(f'C{i:02d}',i) for i in range(1,6)],authorized_sources=True)
    assert len(calls)==4 and len(m.jobs)==1

def test_three_saved_fourth_fails_can_finalize():
    calls=[]
    def record(u,a,d):
        calls.append(u)
        if u.endswith('/4.png') or u.endswith('/5.png'):raise SourceHTTPError(500)
        return fetch(u,a,d)
    m,c=make(record);r=collect_fallback(m,[candidate(i) for i in range(1,7)],authorized_sources=True)
    assert r['saved']==3 and r['stop_reason']=='slot_attempt_limit'
    assert r['minimum_file_count_met'] and not r['target_file_count_met']
    assert m.finalize(r['job_id'],markers(3),'test','test')['article_included']
    assert len(calls)==5

def test_duplicate_pool_and_latest_date_restriction():
    calls=[]
    def record(u,a,d):calls.append(u);return fetch(u,a,d)
    m,c=make(record);a=candidate(1);old=candidate(2);old['capture_date']='2020-01-01'
    with pytest.raises(ValueError,match='within the last 30 days'):collect_fallback(m,[a,old],authorized_sources=True)
    assert not calls
    r=collect_fallback(m,[a,a,candidate(2),candidate(3)],authorized_sources=True)
    assert r['saved']==3 and len(calls)==3
    with pytest.raises(ValueError,match='mapping mismatch'):m.finalize(r['job_id'],markers(3)+'\n[이미지 C05 — 05_연예인사진/C05.jpg]','test','test')

def test_hybrid_threshold_three():
    for n in (2,3,4):
        w=[row(f'https://allowed.example/{i}.jpg','wikimedia') for i in range(n)]
        r=hybrid_search(Search({'wikimedia':w,'openverse':[]}),'actor')
        assert r['minimum_recent_candidate_count_met']==(n>=3)

def test_explicit_three_stops_without_fourth_request():
    calls=[]
    def record(u,a,d):calls.append(u);return fetch(u,a,d)
    m,c=make(record);r=collect_fallback(m,[candidate(i) for i in range(1,6)],target=3,authorized_sources=True)
    assert r['status']=='target_reached' and r['saved']==3 and len(calls)==3


def test_total_cap_with_legacy_product_slots():
    calls=[]
    def record(u,a,d):calls.append(u);return fetch(u,a,d)
    m,c=make(record);r=m.collect([it(f'C{i:02d}',i) for i in range(1,5)],authorized_sources=True)
    with pytest.raises(ValueError,match='Maximum 4 JPGs'):m.collect([it('P01',5)],r['job_id'],True)
    assert len(calls)==4 and len(m.get(r['job_id'])['files'])==4
