"""Personal beta. A secret URL is a limited capability, not full OAuth."""
import io, os, re, secrets, threading, time
import uvicorn
from mcp.server.fastmcp import FastMCP, Image as MCPImage
from PIL import Image
from starlette.responses import JSONResponse, Response
from collector import collect, build_zip
from image_test import fetch_sample, make_zip

TOKEN=os.environ.get('MCP_PATH_TOKEN','')
if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',TOKEN):
    raise RuntimeError('Set MCP_PATH_TOKEN to a random 32+ character URL-safe secret in Render')
ALLOWED=set(s.strip().lower() for s in os.environ.get('IMAGE_ALLOWED_HOSTS','upload.wikimedia.org').split(',') if s.strip())
BASE=os.environ.get('RENDER_EXTERNAL_URL','').rstrip('/')
PORT=int(os.environ.get('PORT','8000'))
TTL=1200
mcp=FastMCP('IMAGE MCP V1 beta',host='0.0.0.0',port=PORT,stateless_http=True,json_response=True,streamable_http_path='/mcp/'+TOKEN)
lock=threading.Lock(); jobs={}; sample=None; last_attempt=float('-inf')

def prune():
    for k in list(jobs):
        if time.monotonic()>=jobs[k]['expires']: del jobs[k]

@mcp.tool()
def ping()->str:
    """Check version and connectivity."""
    return 'IMAGE MCP V1 beta connected'

@mcp.tool()
def test_download()->dict:
    """Download one fixed public-domain sample, not a celebrity image."""
    global sample,last_attempt
    with lock:
        prune()
        if sample is None:
            if time.monotonic()-last_attempt<20: return {'status':'error','error':'Rate limit'}
            last_attempt=time.monotonic()
            try: sample=make_zip(fetch_sample())
            except Exception as e: return {'status':'error','error':type(e).__name__+': '+str(e)[:180]}
        if not BASE: return {'status':'error','error':'RENDER_EXTERNAL_URL missing'}
        token=secrets.token_urlsafe(32); jobs.clear(); jobs[token]={'expires':time.monotonic()+TTL,'blob':sample[0],'files':{},'rows':[]}
        return {'status':'ok',**sample[1],'download_url':BASE+'/download/'+token+'.zip','note':'Fixed test image only'}

@mcp.tool()
def collect_images(items:list[dict[str,str]], authorized_sources:bool=False)->dict:
    """Fetch 1–8 public authorized image URLs from the administrator allowlist. Each item: id (C01-C05/P01-P03), url, source_page. Set authorized_sources only after confirming permission. Returns job_id, actual file metadata and failures. No visual matching or rights clearance is performed."""
    global last_attempt
    if not authorized_sources: return {'status':'error','error':'Confirm permission to collect/use images first'}
    if not BASE: return {'status':'error','error':'RENDER_EXTERNAL_URL missing'}
    if not lock.acquire(blocking=False): return {'status':'error','error':'Another operation running'}
    try:
        prune()
        if time.monotonic()-last_attempt<20: return {'status':'error','error':'Rate limit: 20 seconds between collection attempts'}
        last_attempt=time.monotonic()
        try: files,rows=collect(items,ALLOWED)
        except Exception as e: return {'status':'error','error':type(e).__name__+': '+str(e)[:180]}
        if not files: return {'status':'failed','rows':rows,'saved':0}
        token=secrets.token_urlsafe(32); jobs.clear(); jobs[token]={'expires':time.monotonic()+TTL,'files':files,'rows':rows,'blob':None}
        return {'status':'collected' if len(files)==len(items) else 'partial','job_id':token,'saved':len(files),'rows':rows,'expires_in_seconds':TTL,'note':'One job stored at a time; preview and finalize before a new collection.'}
    finally: lock.release()

@mcp.tool()
def preview_image(job_id:str,image_id:str)->MCPImage:
    """Return a JPEG preview of one actually saved image for visual inspection. Original remains in ZIP."""
    with lock:
        prune(); job=jobs.get(job_id)
        if not job or image_id not in job['files']: raise ValueError('Job or image missing/expired')
        raw=job['files'][image_id]
    with Image.open(io.BytesIO(raw)) as im:
        im.thumbnail((1000,1000)); out=io.BytesIO(); im.convert('RGB').save(out,'JPEG',quality=85)
    return MCPImage(data=out.getvalue(),format='jpeg')

@mcp.tool()
def create_blog_zip(job_id:str,article:str='',keywords:str='',verification:str='')->dict:
    """Build ZIP from saved photos and optional TXT. Article must use [이미지 C01 — 05_연예인사진/C01.jpg] style markers exactly once for each saved photo. Product match and rights must be verified separately. Empty article creates a photo-only ZIP."""
    with lock:
        prune(); job=jobs.get(job_id)
        if not job or not job['files']: return {'status':'error','error':'Job missing/expired'}
        try: blob,c,p=build_zip(job['files'],job['rows'],article,keywords,verification)
        except Exception as e: return {'status':'error','error':type(e).__name__+': '+str(e)[:180]}
        job['blob']=blob
        return {'status':'zip_ready','celebrity_files':c,'product_files':p,'zip_bytes':len(blob),'article_included':bool(article),'minimum_file_count_met':c>=3 and p>=2,'download_url':BASE+'/download/'+job_id+'.zip','expires_in_seconds':max(0,int(job['expires']-time.monotonic())),'note':'Technical ZIP check only; not product verification PASS.'}

@mcp.custom_route('/health',methods=['GET'])
async def health(request): return JSONResponse({'status':'ok','version':'1.0-beta'})

@mcp.custom_route('/download/{token}.zip',methods=['GET'])
async def download(request):
    token=request.path_params['token']; job=jobs.get(token)
    if not job or time.monotonic()>=job['expires'] or job['blob'] is None: return JSONResponse({'error':'Missing or expired ZIP'},status_code=404)
    return Response(job['blob'],media_type='application/zip',headers={'Content-Disposition':'attachment; filename="image_mcp_blog.zip"','Cache-Control':'no-store','Referrer-Policy':'no-referrer'})

if __name__=='__main__':
    uvicorn.run(mcp.streamable_http_app(),host='0.0.0.0',port=PORT,access_log=False)
