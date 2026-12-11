"""V1.3 regression tests; fake network/clock, synthetic images only."""
import io, os, zipfile
from PIL import Image
import pytest
from collector import ID, MAX_BYTES, MAX_JPEG_BYTES, MAX_PIXELS, MAX_SIDE, jpg, path, user_agent, source_retry_after, parse_url
from test_v11 import make, img, it

def setup(count):
    m,c=make(lambda u,a,d:img(int(u.rsplit('/',1)[1].split('.')[0])))
    ids=[f'C{i:02d}' for i in range(1,count+1)]
    r=m.collect([it(k,i+1) for i,k in enumerate(ids[:8])],authorized_sources=True)
    token=r['job_id']
    if count>8: r=m.collect([it(k,i+9) for i,k in enumerate(ids[8:])],token,True)
    article='테스트 원고 — 발행 금지\n\n'+'\n\n'.join(f'[이미지 {k} — {path(k)}]' for k in ids)
    return m,token,r,article

def test_10_celeb_and_c10_marker():
    m,t,r,a=setup(10)
    assert r['saved']==10 and r['product_files']==0 and r['target_file_count_met']
    z=m.finalize(t,a,'키워드','이미지 출처 검증 테스트')
    assert z['article_included'] and z['zip_integrity_verified'] and z['editor_evidence_count']==0
    with zipfile.ZipFile(io.BytesIO(m.get(t)['blob'])) as f:
        assert len([n for n in f.namelist() if n.endswith('.jpg')])==10
        assert any(n.endswith('/C10.jpg') for n in f.namelist())
        assert any(n.endswith('/03_이미지검증로그.txt') for n in f.namelist())
        assert not any('/06_제품사진/' in n for n in f.namelist())
    assert ID.fullmatch('C10') and not ID.fullmatch('C11')
    with pytest.raises(ValueError): m.collect([it('C11',11)],t,True)

def test_six_minimum_and_missing_keywords_or_log():
    m,t,r,a=setup(6)
    assert r['minimum_file_count_met'] and not r['target_file_count_met']
    for kw,log in [('', 'test'),('test','')]:
        with pytest.raises(ValueError): m.finalize(t,a,kw,log)
    assert m.finalize(t,a,'test','test')['article_included']

def test_gap_rejected_even_if_count_six():
    m,t,r,a=setup(5)
    m.collect([it('C07',7)],t,True)
    with pytest.raises(ValueError,match='consecutive'): m.finalize(t,a,'test','test')

def test_large_image_resized_and_compressed():
    # 2800x2600 random RGB PNG >5 MiB but <12 MiB by using one random channel.
    raw=Image.frombytes('L',(2800,2600),os.urandom(2800*2600))
    b=io.BytesIO();raw.save(b,'PNG'); payload=b.getvalue()
    assert 5*1024*1024<len(payload)<MAX_BYTES
    data,meta=jpg(payload)
    assert max(meta['width'],meta['height'])<=MAX_SIDE and len(data)<=MAX_JPEG_BYTES
    assert meta['width']<2800
    with Image.open(io.BytesIO(data)) as check: assert check.format=='JPEG';check.load()

def test_oversize_input_rejected():
    with pytest.raises(ValueError,match='size limit'): jpg(b'x'*(MAX_BYTES+1))

def test_pixel_limit_rejected():
    b=io.BytesIO();Image.new('L',(4100,4100)).save(b,'PNG')
    with pytest.raises(ValueError,match='oversized'): jpg(b.getvalue())

def test_contact_and_backoff_preserved(monkeypatch):
    monkeypatch.setenv('IMAGE_COLLECTOR_CONTACT','operator@example.org')
    assert 'operator@example.org' in user_agent()
    assert source_retry_after(429,None)==300
    assert source_retry_after(429,'900')==900
    monkeypatch.setenv('IMAGE_COLLECTOR_CONTACT','secret\nheader')
    with pytest.raises(ValueError): user_agent()

def test_https_allowlist_preserved():
    for u in ['http://allowed.example/img.jpg','https://other.example/img.jpg','https://u:p@allowed.example/img.jpg','https://allowed.example:80/img.jpg']:
        with pytest.raises(ValueError): parse_url(u,{'allowed.example'})

def test_max_jobs_and_expiry():
    m,c=make(lambda *a:img(1))
    a=m.collect([it('C01',1)],authorized_sources=True)
    b=m.collect([it('C01',1)],authorized_sources=True)
    with pytest.raises(ValueError,match='Active job limit'):m.collect([it('C01',1)],authorized_sources=True)
    c.sleep(1801);m.prune();assert not m.jobs
