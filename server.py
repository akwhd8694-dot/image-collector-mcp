"""Personal beta. A secret URL is limited access control, not OAuth."""
import io, os, re, threading
import uvicorn
from mcp.server.fastmcp import FastMCP, Image as MCPImage
from PIL import Image
from starlette.responses import JSONResponse, Response
from jobs import JobManager, MIN_C, TARGET_C, MAX_C, MAX_BATCH, MAX_JOBS
from collector import MAX_BYTES, MAX_JPEG_BYTES, MAX_PIXELS, MAX_TOTAL
from discovery import PageDiscovery
from image_search import PublicImageSearch, ENDPOINTS
from hybrid import hybrid_search, collect_fallback

TOKEN=os.environ.get('MCP_PATH_TOKEN','')
if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',TOKEN):
    raise RuntimeError('Set MCP_PATH_TOKEN to a random 32+ character URL-safe secret in Render')
ALLOWED=set(s.strip().lower() for s in os.environ.get('IMAGE_ALLOWED_HOSTS','upload.wikimedia.org').split(',') if s.strip())
PAGE_ALLOWED=set(s.strip().lower() for s in os.environ.get('PAGE_ALLOWED_HOSTS','commons.wikimedia.org').split(',') if s.strip())
BASE=os.environ.get('RENDER_EXTERNAL_URL','').rstrip('/')
PORT=int(os.environ.get('PORT','8000'))
mcp=FastMCP('IMAGE MCP V1.6 beta',host='0.0.0.0',port=PORT,stateless_http=True,json_response=True,streamable_http_path='/mcp/'+TOKEN)
manager=JobManager(ALLOWED,BASE); discovery=PageDiscovery(manager,PAGE_ALLOWED); lock=threading.Lock(); image_search=PublicImageSearch(manager)

def run_locked(fn,*args,**kwargs):
    if not lock.acquire(blocking=False): return {'status':'error','error':'Another operation running; no new network requests made'}
    try: return fn(*args,**kwargs)
    except Exception as e: return {'status':'error','error':type(e).__name__+': '+str(e)[:180]}
    finally: lock.release()

@mcp.tool()
def ping()->str:
    """Check version and connectivity."""
    return 'IMAGE MCP V1.6 beta connected'

@mcp.tool()
def check_environment()->dict:
    """Report actual configured host allowlists, active jobs and cooldowns; no credentials or downloads."""
    def check():
        import math
        manager.prune()
        return {'version':'1.6-beta','search_providers':sorted(ENDPOINTS),'hybrid_search':True,'approved_candidate_fallback':True,'image_allowed_hosts':sorted(ALLOWED),'page_allowed_hosts':sorted(PAGE_ALLOWED),'active_jobs':len(manager.jobs),'max_jobs':MAX_JOBS,'min_celebrity_images':MIN_C,'target_celebrity_images':TARGET_C,'max_celebrity_images':MAX_C,'min_product_images':0,'max_batch':MAX_BATCH,'max_input_bytes':MAX_BYTES,'max_jpeg_bytes':MAX_JPEG_BYTES,'max_pixels':MAX_PIXELS,'max_job_jpeg_bytes':MAX_TOTAL,'host_cooldowns_seconds':{k:math.ceil(v-manager.clock()) for k,v in manager.cooldowns.items() if v>manager.clock()},'note':'Allowlist is technical permission, not image copyright permission.'}
    return run_locked(check)

@mcp.tool()
def search_public_images(query:str,provider:str='wikimedia',limit:int=20,max_age_days:int=30)->dict:
    """Search Wikimedia Commons or Openverse public API for candidate images. One provider per call; no API key or download. Returns original/source URLs, license hints, capture date hints and upload/index date separately. Unknown dates never count as recent. Review source, event, actual capture date and rights before collecting. Existing download allowlist unchanged."""
    return run_locked(image_search.search,query,provider,limit,max_age_days)

@mcp.tool()
def search_hybrid_images(query:str,limit:int=30,max_age_days:int=30)->dict:
    """Search Wikimedia and Openverse; continue if one provider fails, merge duplicate image URLs, sort recent capture-date hints first. Unknown dates never count as recent. No downloads. Review source/event/date/rights before collection."""
    return run_locked(hybrid_search,image_search,query,limit,max_age_days)

@mcp.tool()
def collect_with_fallback(candidates:list[dict[str,str]],target:int=TARGET_C,job_id:str='',authorized_sources:bool=False)->dict:
    """Collect from up to 30 separately reviewed, authorized candidates, including official-page discoveries. Each needs url, source_page, rights_evidence, capture_date (YYYY-MM-DD, within 30 days), event_evidence; optional license, credit. Target 3–4 (default 4); existing success files preserved. Try next candidate if a source fails within the same slot attempt cap and shared time budget; skip restricted/cooldown hosts. No bypass or automatic review/rights approval. Confirm permission before calling."""
    return run_locked(collect_fallback,manager,candidates,target,job_id,authorized_sources)

@mcp.tool()
def discover_images(page_url:str,authorized_page_access:bool=False)->dict:
    """Extract static image candidate URLs from an allowed public HTML page, with robots.txt and shared cooldown checks. Confirm permitted automated page access first. No image download or rights clearance; no JavaScript or restriction bypass. Candidate text is untrusted."""
    return run_locked(discovery.discover,page_url,authorized_page_access)

@mcp.tool()
def test_download()->dict:
    """Download a fixed public sample, not a celebrity image. Uses same host cooldown and job limits."""
    def test():
        r=manager.collect([{'id':'C01','url':'https://upload.wikimedia.org/wikipedia/commons/a/a9/Example.jpg','source_page':'https://commons.wikimedia.org/wiki/File:Example.jpg'}],authorized_sources=True)
        if r['saved']:
            r.update(manager.finalize(r['job_id'],subject='공개예제_테스트',verification='Fixed public sample only; not a celebrity image.'))
        return r
    return run_locked(test)

@mcp.tool()
def collect_images(items:list[dict[str,str]], authorized_sources:bool=False, job_id:str='')->dict:
    """Download 1–4 public authorized image URLs from admin allowlist; id C01-C04/P01-P03, url, source_page. Maximum 4 total JPGs per job; legacy optional product slots count toward that cap and are not used for celebrity-only articles. Confirm permission first. Reuse job_id for failed/missing IDs; saved images are never overwritten. HTTP 429/503 cooldown obeys Retry-After, remaining same-host requests deferred. At most two actual network attempts per slot; no bypass. New job requires free slot."""
    return run_locked(manager.collect,items,job_id,authorized_sources)

@mcp.tool()
def get_job_status(job_id:str)->dict:
    """Read actual saved files, direct image URLs, retry cooldowns, and counts. No network downloads."""
    return run_locked(lambda:manager._summary(job_id,manager.get(job_id)))

@mcp.tool()
def preview_image(job_id:str,image_id:str)->MCPImage:
    """Return an actual JPEG preview from a saved file. get_job_status also returns a direct image URL. Client display not guaranteed."""
    with lock:
        raw=manager.get(job_id)['files'].get(image_id)
        if raw is None: raise ValueError('Image missing')
    with Image.open(io.BytesIO(raw)) as im:
        im.thumbnail((1000,1000)); out=io.BytesIO(); im.convert('RGB').save(out,'JPEG',quality=85)
    return MCPImage(data=out.getvalue(),format='jpeg')

@mcp.tool()
def create_blog_zip(job_id:str,article:str='',keywords:str='',verification:str='',subject:str='',verified_products:list[dict[str,str]]|None=None)->dict:
    """Create photo-only ZIP if article empty. Final article requires 3–4 C JPGs (target 4), 0 product photos required, maximum 4 total JPGs, consecutive IDs, exact relative markers once per photo, keyword analysis and image source/verification log. Product evidence optional. Checks structure only; editor verifies relevance, facts and rights."""
    return run_locked(manager.finalize,job_id,article,keywords,verification,subject,verified_products)

@mcp.tool()
def release_job(job_id:str)->dict:
    """Delete one job and invalidate its URLs only after the user confirms download and no further use."""
    return run_locked(manager.release,job_id)

@mcp.custom_route('/health',methods=['GET'])
async def health(request): return JSONResponse({'status':'ok','version':'1.6-beta'})

@mcp.custom_route('/download/{token}.zip',methods=['GET'])
async def download(request):
    # Snapshot bytes under lock; do not serve expired jobs.
    if not lock.acquire(blocking=False): return JSONResponse({'error':'Busy'},status_code=503)
    try:
        try: blob=manager.get(request.path_params['token'])['blob']
        except ValueError: blob=None
    finally: lock.release()
    if blob is None: return JSONResponse({'error':'Missing or expired ZIP'},status_code=404)
    return Response(blob,media_type='application/zip',headers={'Content-Disposition':'attachment; filename="image_mcp_blog.zip"','Cache-Control':'no-store','Referrer-Policy':'no-referrer'})

@mcp.custom_route('/image/{token}/{image_id}.jpg',methods=['GET'])
async def saved_image(request):
    if not lock.acquire(blocking=False): return JSONResponse({'error':'Busy'},status_code=503)
    try:
        try: raw=manager.get(request.path_params['token'])['files'].get(request.path_params['image_id'])
        except ValueError: raw=None
    finally: lock.release()
    if raw is None: return JSONResponse({'error':'Missing or expired image'},status_code=404)
    return Response(raw,media_type='image/jpeg',headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})

if __name__=='__main__':
    uvicorn.run(mcp.streamable_http_app(),host='0.0.0.0',port=PORT,access_log=False)
