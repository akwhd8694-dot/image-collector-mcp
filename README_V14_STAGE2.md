# IMAGE MCP V1.4 — 2차 무료 이미지 검색 연동

## 적용 파일 (4개)
- server.py (교체)
- image_search.py (신규)
- test_v14.py (신규)
- README_V14_STAGE2.md (신규)

V1.3 업데이트 ZIP의 server.py 기준. collector.py, jobs.py, discovery.py, requirements.txt와 기존 README는 변경하지 않는다. 현재 Render에 설정된 이미지/페이지 허용 목록과 연락처, 토큰은 유지한다. 기존 다운로드 경로도 유지한다. 재배포 시 메모리 기반 작업이 사라질 수 있으므로 필요한 ZIP은 먼저 보관한다.

## 적용
ZIP 압축 해제 후 기존 GitHub 저장소의 루트에 4개 파일을 업로드하고 Commit changes. Render 자동 배포 확인. 기존 ChatGPT 플러그인 도구 목록을 새로 고친다. check_environment에서 version=1.4-beta, search_providers=[openverse,wikimedia]를 확인한다. 기존 환경 변수 변경 및 API 키, 결제수단 등록 불필요.

## 신규 도구 search_public_images
query: 검색어(최대 120자), provider: wikimedia 또는 openverse, limit: 1~30(기본 20), max_age_days: 1~365(기본 30). 한 호출에 공급처 1개. 예: query='금새록', provider='wikimedia', limit=20, max_age_days=30.
- Wikimedia: 파일 검색, imageinfo 및 DateTimeOriginal 메타데이터 조회. 촬영일 후보와 업로드 시점 분리. 실제 촬영일 여부는 원문 검증 필요.
- Openverse: 상업적 이용/변경 허용 라이선스 유형 검색 필터 적용. 색인 날짜는 촬영일이 아니므로 검색 결과의 촬영일은 미확인 처리. 라이선스 필터는 권리 보증이 아니다.
- 최근 날짜 힌트, 미확인, 기간 밖 순으로 정렬. 오래된 자료 및 날짜 불명 자료를 최신 사진으로 자동 인정하지 않는다. 검색 결과는 후보이며 다운로드 허용 목록에 자동 추가하지 않는다.
- 기존 공개 DNS 확인, TLS, 고정 API 주소, 응답 2MiB 제한, 요청 간격, 공유 HTTP 429/503 유예, 접근 거부 시 재요청 제한 유지. 5분 결과 캐시. 출처 확인 후 기존 collect_images로 다운로드한다.
- 3차 공급처 자동 전환 및 4차 실전 수집은 이번 패치에 포함되지 않는다.

## 검증 결과
V1.3 기존 17개 + 신규 6개 = 23개 테스트 통과. 모의 API 응답 및 합성 이미지 기반. Pillow 과대 픽셀 테스트에서 예상 경고 1건, 거부 정상. 현재 환경에 mcp 패키지가 없어 실제 MCP 런타임 및 Render 배포/API 호출 검증은 하지 못했다. 코드 문법 검사 통과. Openverse 익명 API 사용 한도 및 이용 조건 준수, 향후 상업적/대량 이용 과금 가능성 있음.

공식 문서:
https://www.mediawiki.org/wiki/API:Imageinfo
https://www.mediawiki.org/wiki/Extension:CommonsMetadata
https://api.openverse.org/v1/
https://docs.openverse.org/terms_of_service
