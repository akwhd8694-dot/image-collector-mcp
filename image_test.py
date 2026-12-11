"""Fixed public-domain sample only. No arbitrary URL or private inputs."""
import hashlib
import io
import zipfile
import requests
from PIL import Image

SOURCE = 'https://upload.wikimedia.org/wikipedia/commons/a/a9/Example.jpg'
SOURCE_PAGE = 'https://commons.wikimedia.org/wiki/File:Example.jpg'
MAX_BYTES = 2 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 12_000_000


def fetch_sample():
    with requests.get(SOURCE, stream=True, timeout=(5, 10),
                      allow_redirects=False,
                      headers={'User-Agent': 'PersonalImageMCP-Test/1.0 (single public example image)'}) as r:
        if r.status_code != 200:
            raise ValueError(f'Image HTTP status {r.status_code}')
        if not r.headers.get('Content-Type', '').lower().startswith('image/'):
            raise ValueError('Response is not an image')
        data = bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError('Image exceeds size limit')
        return bytes(data)


def make_zip(raw):
    with Image.open(io.BytesIO(raw)) as im:
        if im.width * im.height > 12_000_000:
            raise ValueError('Image exceeds pixel limit')
        im.verify()
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        output = io.BytesIO()
        if im.format == 'JPEG':
            jpg = raw
        else:
            im.convert('RGB').save(output, 'JPEG', quality=95)
            jpg = output.getvalue()
    with Image.open(io.BytesIO(jpg)) as check:
        check.load()
        assert check.format == 'JPEG'
        width, height = check.size
    info = {'width': width, 'height': height, 'jpeg_bytes': len(jpg),
            'sha256': hashlib.sha256(jpg).hexdigest(), 'source': SOURCE}
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('05_연예인사진/TEST01.jpg', jpg)
        z.writestr('00_테스트결과.txt', '연결 테스트용 공개 예제 이미지 (연예인 사진 아님)\n'
                   + SOURCE_PAGE + '\n' + '\n'.join(f'{k}: {v}' for k, v in info.items()))
    blob = out.getvalue()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.testzip() is None
        assert z.read('05_연예인사진/TEST01.jpg') == jpg
    return blob, info
