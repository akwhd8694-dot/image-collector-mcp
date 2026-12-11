# IMAGE MCP V1.3 — 연예인 사진 중심 운영 업데이트

기존 V1.2 및 collector.py 통신 개선판을 기준으로 작성. 기존 GitHub 저장소 루트에 이 패치의 7개 파일을 올려 교체한다. discovery.py, image_test.py, requirements.txt는 기존 파일을 유지한다. Render 환경 변수와 MCP 연결 주소 유지. 저장소와 서버는 이 패치 제작 시 직접 변경하지 않았다.

## 변경 조건
- C01~C10, 한 번에 최대 8개 요청; 9~10장은 기존 job_id로 추가 수집.
- 발행용 ZIP: 연예인 실제 JPG 최소 6장, 목표 8장. P01~P03은 선택 사항이며 제품 사진/제품 근거 최소 0개. 모든 저장 파일 ID 연속, 본문에 각 파일의 `[이미지 C06 — 05_연예인사진/C06.jpg]` 같은 정확한 경로 표기 1회씩 필요. 키워드 분석 및 이미지 출처 검증 로그 필수.
- ZIP: 01_블로그원고.txt, 02_키워드분석.txt, 03_이미지검증로그.txt, 04_이미지목록_출처.txt, 05_연예인사진/*.jpg, 00_검수결과.txt, 08_이미지시도로그.txt. P 사진은 있을 경우만 포함. article이 비어 있으면 사진 전용 ZIP(발행 완료 아님). 원고 포함 여부와 수량을 따로 확인한다.
- 입력 파일 최대 12 MiB, 최대 1600만 픽셀, 출력 긴 변 2560 px, JPEG 개별 5 MiB, 작업 JPEG 합계 20 MiB. 한도를 넘으면 거부. 대용량 파일도 무조건 처리되는 것은 아니다.
- 기존 HTTPS 호스트 허용 목록, 공개 DNS 확인, 접근 권한 확인, robots 검사(페이지 탐색), 중복 픽셀 해시 검사, 성공 파일 보존, 요청 간격 및 HTTP 429/503 유예, 최대 2개 작업/30분 만료 유지. IMAGE_COLLECTOR_CONTACT 유지. 외부 접근 제한 우회 없음. NAEO 포화도 0.30 이하 선별은 편집 단계에서 적용하며 서버는 NAEO 수치를 독립 검증하지 않는다.

## 적용 순서
1. 필요한 기존 ZIP을 다운로드해 보존한다. 서버 재배포 시 메모리 작업 및 다운로드 링크가 사라질 수 있다.
2. GitHub 저장소 루트에 패치 ZIP을 풀어 얻은 7개 파일을 업로드하고 Commit changes. 기존 discovery.py, requirements.txt, image_test.py를 삭제하지 않는다.
3. Render 자동 배포 성공 여부 확인. Build: pip install -r requirements.txt / Start: python server.py. 환경 변수 및 기존 MCP 주소 유지.
4. ChatGPT 기존 플러그인 도구 새로 고침. ping: IMAGE MCP V1.3 beta connected, check_environment: version 1.3-beta, min_celebrity_images 6, target_celebrity_images 8, max_celebrity_images 10, min_product_images 0.
5. 실제 A급 이상 주제로 C01~C06 사진 수집 및 원고 ZIP 검증. 서버는 편집자의 키워드 등급과 사실, 사진 관련성, 게시 권리를 보증하지 않는다.

## 로컬 테스트
`python -m py_compile *.py`
`python -m pytest -q test_v11.py test_v12.py test_v13.py`
모의 네트워크·합성 이미지 기반 17개 통과. 1600만 픽셀 초과 검사에서 Pillow 경고 1건이 발생했으며 실제 거부 확인. 현재 실행 환경에는 mcp 패키지가 없어 MCP 런타임 통합 테스트 및 Render 실제 배포 검증은 미실시.
