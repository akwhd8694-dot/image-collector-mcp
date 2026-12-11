# IMAGE MCP V1.1 beta — 이미지 수집 개선판

## 업데이트 방법
기존 image-collector-mcp GitHub 저장소 루트에 ZIP의 6개 배포 파일과 선택적 오프라인 검사 파일 test_v11.py를 업로드하여 같은 이름의 파일을 교체한다. 새 서버나 유료 요금제는 필요하지 않다. Render의 기존 환경 변수 MCP_PATH_TOKEN 및 IMAGE_ALLOWED_HOSTS는 유지한다. 서버 URL과 비밀 경로는 V1과 동일하다. Render 배포 성공 후 ChatGPT의 IMAGE MCP V1 설정에서 도구 새로 고침을 실행한다. ping 응답이 IMAGE MCP V1.1 beta connected인지 확인한다.

Build: pip install -r requirements.txt
Start: python server.py
Health: /health
MCP: 기존 /mcp/토큰 경로 (토큰을 채팅, 스크린샷, 공개 저장소에 노출하지 않음)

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
python -m pytest -q test_v11.py (pytest가 있는 별도 테스트 환경에서 실행; Render의 실행 필수 아님)
합성 PNG 데이터를 사용한 모의 다운로드 테스트 4개 통과: 429 유예 및 재수집·작업 보존, 중복/미허용 도메인/권한 검사, 파일 수량·제품 필드·이미지 매핑·ZIP 검사, 403 재시도 금지 및 최대 요청 수 제한. 새 버전의 실제 Render 배포, MCP 연결 및 외부 이미지 수집은 아직 검증 전이다.
