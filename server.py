"""Public, fixed-input proof of concept. Not a production image collector."""
import os
import threading
import time
from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse, Response
from image_test import fetch_sample, make_zip

mcp = FastMCP('IMAGE MCP TEST', host='0.0.0.0',
              port=int(os.environ.get('PORT', '8000')),
              stateless_http=True, json_response=True)
lock = threading.Lock()
cache = None
last_attempt = float('-inf')

@mcp.tool()
def ping() -> str:
    """Confirm that the test MCP server responds."""
    return 'IMAGE MCP TEST connected'

@mcp.tool()
def test_download() -> dict:
    """Download one fixed public-domain example JPEG, validate it and build a ZIP. No user URL accepted."""
    global cache, last_attempt
    base = os.environ.get('RENDER_EXTERNAL_URL', '').rstrip('/')
    if not base:
        return {'status': 'error', 'error': 'RENDER_EXTERNAL_URL is not set'}
    with lock:
        if cache is None:
            if time.monotonic() - last_attempt < 60:
                return {'status': 'error', 'error': 'Retry after 60 seconds'}
            last_attempt = time.monotonic()
            try:
                cache = make_zip(fetch_sample())
            except Exception as e:
                return {'status': 'error', 'error': f'{type(e).__name__}: {str(e)[:250]}'}
        blob, info = cache
        return {'status': 'ok', 'image_count': 1, **info,
                'zip_bytes': len(blob), 'download_url': base + '/download/test.zip',
                'note': 'Fixed public sample only; not a celebrity image.'}

@mcp.custom_route('/health', methods=['GET'])
async def health(request):
    return JSONResponse({'status': 'ok'})

@mcp.custom_route('/download/test.zip', methods=['GET'])
async def download_zip(request):
    saved = cache
    if saved is None:
        return JSONResponse({'error': 'Run test_download first; cache resets on server restart.'}, status_code=404)
    return Response(saved[0], media_type='application/zip',
                    headers={'Content-Disposition': 'attachment; filename="image_mcp_test.zip"',
                             'Cache-Control': 'no-store'})

if __name__ == '__main__':
    mcp.run(transport='streamable-http')
