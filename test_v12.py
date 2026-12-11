"""Offline fixtures only; no live requests or celebrity data."""
import io, zipfile, hashlib
import pytest
from discovery import extract_candidates, PageDiscovery
from collector import SourceHTTPError, path
from test_v11 import make, img, it

PAGE='https://page.example/campaign'
HTML='''<html><head><meta property="og:image" content="//allowed.example/hero.jpg"><script type="application/ld+json">{"image":[{"url":"https://allowed.example/product.png"}]}</script></head><body><img src="/logo.png"><img width="20" src="/small.jpg"><img data-src="//allowed.example/look.jpg" src="data:image/png;base64,a"><picture><source srcset="https://allowed.example/look2.jpg 1x, https://allowed.example/look3.jpg 2x"></picture><img src="https://unknown.example/photo.jpg"><img src="https://allowed.example/hero.jpg"><img src="http://allowed.example/unsafe.jpg"><img src="https://user:pass@allowed.example/private.jpg"></body></html>'''

def test_candidate_extraction_and_filtering():
    rows,total=extract_candidates(HTML,PAGE,{'allowed.example'})
    assert total==6 and len(rows)==6
    assert sum(r['download_host_allowed'] for r in rows)==5
    assert rows[-1]['host']=='unknown.example'
    assert len({r['url'] for r in rows})==6
    assert all(r['source_page']==PAGE for r in rows)

def test_page_authorization_and_robots():
    m,c=make(lambda *a: img(1)); calls=[]
    def fetch(u,*a):
        calls.append(u); return b'User-agent: *\nDisallow: /campaign\n'
    d=PageDiscovery(m,{'page.example'},fetch)
    for url,approved in ((PAGE,False),('https://other.example/campaign',True)):
        with pytest.raises(ValueError): d.discover(url,approved)
    assert not calls
    with pytest.raises(ValueError,match='robots.txt'): d.discover(PAGE,True)
    assert calls==['https://page.example/robots.txt']

def test_page_cache_and_shared_cooldown():
    m,c=make(lambda *a: img(1)); calls=[]
    def fetch(u,*a):
        calls.append(u)
        if u.endswith('robots.txt'): return b'User-agent: *\nDisallow:\n'
        if u.endswith('/blocked'): raise SourceHTTPError(429,120)
        return HTML.encode()
    d=PageDiscovery(m,{'page.example'},fetch)
    r=d.discover(PAGE,True); assert r['candidate_count']==6 and not r['cached']
    assert d.discover(PAGE,True)['cached'] and len(calls)==2
    with pytest.raises(SourceHTTPError): d.discover('https://page.example/blocked',True)
    with pytest.raises(ValueError,match='cooldown'): d.discover('https://page.example/another',True)
    assert len(calls)==3 and m.cooldowns['page.example']-c()>=120

def test_zip_full_target_counts_and_integrity():
    m,c=make(lambda u,a,d:img(int(u.rsplit('/',1)[1].split('.')[0])))
    ids=['C01','C02','C03','C04','C05','P01','P02']
    r=m.collect([it(k,i+1) for i,k in enumerate(ids)],authorized_sources=True)
    assert r['saved']==7 and r['target_file_count_met']
    article='\n\n'.join(f'[이미지 {k} — {path(k)}]' for k in ids)
    ev=[{'image_id':f'P0{i}','product_name':f'MOCK {i}','color':'test','official_url':'https://example.org/product','wearing_evidence_url':'https://example.org/scene'} for i in (1,2)]
    z=m.finalize(r['job_id'],article,'mock keywords','synthetic test only','mock',ev)
    blob=m.get(r['job_id'])['blob']; assert z['zip_sha256']==hashlib.sha256(blob).hexdigest()
    assert z['zip_integrity_verified'] and z['target_file_count_met'] and len(z['actual_jpg_paths'])==7
    with zipfile.ZipFile(io.BytesIO(blob)) as f:
        assert f.testzip() is None
        assert all(p in f.namelist() for p in z['actual_jpg_paths'])
