import json
from datetime import date
import pytest
from image_search import PublicImageSearch, normalize
from collector import SourceHTTPError
from test_v11 import make

TODAY=date(2026,12,12)

def wiki(dt,stamp='2026-12-11T00:00:00Z'):
    return {'query':{'pages':[{'title':'File:Photo.jpg','imageinfo':[{'url':'https://allowed.example/photo.jpg','descriptionurl':'https://commons.wikimedia.org/wiki/File:Photo.jpg','mime':'image/jpeg','timestamp':stamp,'extmetadata':{'DateTimeOriginal':{'value':dt},'Artist':{'value':'<b>Author</b>'},'LicenseShortName':{'value':'CC BY 4.0'}}}]}]}}

def test_old_capture_new_upload():
    r=normalize('wikimedia',wiki('2026-01-28'),{'allowed.example'},30,TODAY)[0]
    assert r['recency_status']=='outside_window_hint' and r['creator']=='Author'
    assert r['download_host_allowed'] and r['editor_review_required']

def test_recent_metadata_and_unknown():
    for d,status in [('2026-12-03','within_window_hint'),('December 2026','unknown_or_invalid'),('2026-12-13','unknown_or_invalid'),('','unknown_or_invalid')]:
        assert normalize('wikimedia',wiki(d),set(),30,TODAY)[0]['recency_status']==status

def test_openverse_index_not_capture():
    r=normalize('openverse',{'results':[{'url':'https://other.example/a.jpg','foreign_landing_url':'https://other.example/source','indexed_on':'2026-12-12','license':'by'}]},set(),30,TODAY)[0]
    assert r['recency_status']=='unknown_or_invalid' and not r['download_host_allowed']

def test_fixed_api_cache_and_escaped_query():
    m,c=make(lambda *a:None); calls=[]
    def fetch(url,hosts,*args):
        calls.append((url,hosts));return json.dumps(wiki('2026-12-03')).encode()
    s=PublicImageSearch(m,fetch,lambda:TODAY)
    r=s.search('금새록 & test'); assert r['recent_metadata_hint_count']==1
    assert s.search('금새록 & test')['cached'] and len(calls)==1
    assert calls[0][1]=={'commons.wikimedia.org'} and '%26' in calls[0][0]
    with pytest.raises(ValueError):s.search('abc','https://example.org')

def test_429_shared_cooldown():
    m,c=make(lambda *a:None); calls=[]
    def fetch(*a):
        calls.append(a);raise SourceHTTPError(429,900)
    s=PublicImageSearch(m,fetch,lambda:TODAY)
    with pytest.raises(SourceHTTPError):s.search('abc')
    with pytest.raises(ValueError,match='cooldown'):s.search('different')
    assert len(calls)==1 and m.cooldowns['commons.wikimedia.org']-m.clock()>=900

def test_openverse_search_no_download():
    m,c=make(lambda *a:None); calls=[]
    def fetch(url,hosts,*a):
        calls.append((url,hosts));return b'{"results": []}'
    r=PublicImageSearch(m,fetch,lambda:TODAY).search('test','openverse')
    assert r['status']=='no_candidates' and not m.jobs and calls[0][1]=={'api.openverse.org'}
    assert 'license_type=commercial%2Cmodification' in calls[0][0]
