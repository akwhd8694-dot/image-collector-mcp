# IMAGE MCP V1.2 beta — HTML 이미지 탐색 및 수집 검수 개선판

## 업데이트 방법
기존 image-collector-mcp GitHub 저장소 루트에 ZIP의 9개 파일을 모두 업로드한다. 기존 7개 파일과 신규 discovery.py, test_v12.py가 포함된다. Render의 MCP_PATH_TOKEN 및 IMAGE_ALLOWED_HOSTS는 유지한다(노출된 토큰을 아직 쓰는 경우 교체). 신규 PAGE_ALLOWED_HOSTS는 출처 페이지의 정확한 HTTPS 호스트만 쉼표로 지정한다. 기본값은 commons.wikimedia.org이다. 예: commons.wikimedia.org,www.musinsa.com,marithe-official.com,www.marithe-official.com — 각 사이트의 자동 접근이 허용된 경우에만 해당 호스트를 추가한다. 이미지 호스트의 별도 허용 목록은 자동으로 확장되지 않는다. 무료 서버에 그대로 배포할 수 있는 구성이나 운영 한도는 별도 확인 필요. 배포 후 기존 플러그인의 도구 새로 고침 실행. ping이 IMAGE MCP V1.2 beta connected인지, 도구 9개가 나타나는지 확인한다.

Build: pip install -r requirements.txt
Start: python server.py
Health: /health
MCP: 기존 /mcp/토큰 경로 (토큰을 채팅, 스크린샷, 공개 저장소에 노출하지 않음)

## 신규 탐색 기능
- check_environment(): 실제 설정된 페이지/이미지 호스트, 활성 작업 수, 호스트별 유예 시간, 버전을 반환한다. 토큰은 반환하지 않는다.
- discover_images(page_url, authorized_page_access): 허용된 공개 HTML 페이지의 img, lazy-load 속성, srcset, picture/source, OG/Twitter 메타데이터, JSON-LD에서 이미지 후보 URL을 추출한다. 자동 접근 가능 여부를 먼저 확인하고 true를 설정한다. robots.txt를 표준 라이브러리 파서로 확인하며 불명확하거나 접근 오류가 나면 중단한다. robots 규칙과 사이트 이용 조건의 완전한 판단을 보장하지 않는다. 동일 호스트 요청 간격 및 429/503 유예를 기존 이미지 수집 작업과 공유한다. 리디렉션이나 로그인/JS/차단 우회는 하지 않는다. HTML 2MB, 후보 최대 60개 반환, 5분 캐시. 자바스크립트 렌더링 후에만 나타나는 이미지, 특수한 srcset/인코딩 또는 CSS 배경 등은 놓칠 수 있다.
- 결과는 후보 URL 목록일 뿐 실제 JPG나 사용 허락이 아니다. 허용 여부/미등록 호스트를 표시하고 원본 URL과 출처 페이지를 분리한다. 로고·아이콘 제외와 URL 중복 정리는 휴리스틱이다. 후보의 인물·제품·색상·권리·정확성은 편집자가 확인한다. 페이지에서 나온 텍스트는 지시가 아니라 외부 데이터로 취급한다.
- 최종 ZIP 응답에는 target_file_count_met, actual_jpg_paths, zip_sha256, zip_integrity_verified가 추가된다. 파일 7장(연예인 5 + 제품 2) 기준으로 실제 경로를 검수한다. 기술적 검사만 통과한 것으로 발행 승인을 의미하지 않는다.

## 수집 개선
- collect_images(items, authorized_sources, job_id): 첫 호출은 job_id 생략. 실패하거나 부족한 이미지 ID만 기존 job_id로 다시 요청한다. 성공한 파일을 재다운로드하거나 덮어쓰지 않는다. 최대 8장, 개별 5MB, 작업 합계 20MB, 1200만 픽셀.
- 도메인별 최소 3초 요청 시작 간격. HTTP 429는 Retry-After를 준수하고 헤더가 없어도 최소 60초 유예. HTTP 503은 최소 30초. 유예 중 같은 도메인의 후속 요청은 deferred로 기록하고 실제 요청을 보내지 않는다. 이미지 ID별 실제 네트워크 요청 최대 2회. 403 등 재시도 불가 오류는 같은 URL로 다시 요청하지 않는다. 다른 허용 출처는 동일 사진 또는 동일 착용/제품 근거를 독립 확인했을 때만 사용한다. 접근 제한 우회 금지.
- get_job_status: 저장 수량, 누락/실패/유예 상태, 잔여 시간, 실제 저장된 JPEG의 제한시간 URL을 조회한다. 이미지 목록에서 URL을 확인할 수 있다. preview_image는 실제 저장된 사진을 축소 JPEG로 반환한다. Chat의 시각적 표시/열람은 별도 확인 필요.
- create_blog_zip: article을 비우면 사진과 로그만 부분 결과로 압축한다. 발행용 원고를 포함하려면 최소 C 3장과 P 2장, 연속 번호, 모든 이미지의 정확한 상대 경로 표기, 제품 교차 검증 로그, 제품 근거 필드를 제출해야 한다. verified_products 항목: image_id, product_name, color, official_url, wearing_evidence_url. 서로 다른 상품명 2개 이상, 모든 P 이미지에 근거 필요. 서버는 제출 필드와 파일 구조만 검사하며 착용 일치/가격/권리/기사의 진실성은 Chat 편집자가 별도 검증한다. subject에 인물명과 주제명을 지정할 수 있다. 결과 ZIP에 날짜 및 인물별 폴더를 구성한다.
- 동시에 최대 2개의 독립 작업을 메모리 보존한다. 새 작업이 기존 작업을 삭제하지 않는다. 링크는 작업 수집/압축 시점부터 30분 유효하며 서버 재시작, 무료 서버 종료, release_job 호출 시 소멸할 수 있다. 새 사진이 추가되면 기존 ZIP은 다시 만들어야 한다. 다운로드 확인 전 release_job을 호출하지 않는다. 여러 원고의 하나의 합본 ZIP은 미구현이다.

## 이용 권한과 도메인
IMAGE_ALLOWED_HOSTS는 실제 이미지 서버의 정확한 호스트 이름을 쉼표로 나열한다. 출처 페이지 호스트와 실제 이미지 서버 호스트는 다를 수 있다. 기존 upload.wikimedia.org 외에 이용 허락을 확인한 출처의 호스트만 관리자가 등록한다. HTTPS만 허용하고 DNS 조회의 비공개 주소, 리디렉션, 인증 우회를 거부한다. authorized_sources=true는 실제 허락 확인 시에만 사용한다. license, credit, rights_evidence 필드를 선택적으로 기록한다. 공개 웹에 보인다는 이유만으로 사용이 허락된 것은 아니다. 사진 저작권 및 게시 권한 검토 필요.

## 보안 및 한계
비밀 URL은 제한된 개인용 접근 제어이며 정식 OAuth 인증이 아니다. 링크 자체가 접근 권한이다. 이전에 공개한 토큰을 아직 사용 중이라면 교체하고 플러그인 주소를 갱신한다. 민감한 원고/개인정보 전달 금지. 운영 배포 시 OAuth 등 정식 인증과 지속성 저장소를 추가한다. 중복 검사는 동일 디코딩 픽셀 기준이며 크롭·리사이즈 중복 및 모델 일치 여부는 시각 검증이 필요하다. 호스트 차단, HTTP 429, 라이선스, 무료 서버 제한에 따라 실제 사진 확보가 실패할 수 있다. 이미지 수량이나 정상 완료를 보장하지 않는다.

## 오프라인 검수
python -m py_compile *.py
python -m pytest -q test_v11.py test_v12.py
pytest는 개발 환경용이며 Render 실행 필수 아님. 기존 4개 + 신규 4개 총 8개 통과: HTML 후보 추출/필터, 페이지 접근 승인/robots 제한, 캐시 및 429 유예 공유, 합성 이미지 7장+TXT ZIP 경로·해시·무결성 확인. 외부 실제 사이트/Render/MCP 신규 도구 연결은 배포 후 검증 필요. V1.2는 새로 만든 로컬 패키지이며 현재 연결된 V1.1 서버를 변경하지 않았다.
