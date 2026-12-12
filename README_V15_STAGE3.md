# IMAGE MCP V1.5 — 3차 복수 공급처 자동 전환

기준: 직전 V1.4 STAGE2 패치와 V1.3 수집 엔진. 운영 서버 배포 전 로컬 패치.

## 설치

기존 저장소 main 루트에 이 ZIP의 5개 파일을 업로드한다. server.py, jobs.py는 교체, hybrid.py, test_v15.py, README_V15_STAGE3.md는 추가한다. 기존 collector.py, discovery.py, image_search.py, requirements.txt 및 테스트 파일은 유지한다. 환경 변수 변경 없음. 배포 전 필요한 작업 ZIP을 보관한다(인메모리 작업은 재배포 시 사라질 수 있음). Render 배포 성공 후 ChatGPT IMAGE MCP 플러그인을 새로고침한다.

## 신규 도구

1. search_hybrid_images(query, limit=30, max_age_days=30): Wikimedia/Openverse를 각각 검색한다. 한 API 실패 시 다른 API 결과를 반환한다. 결과별 원래 URL, 출처/라이선스/날짜 힌트를 보존한다. Wikimedia 추적 파라미터만 중복 비교 시 제거한다. 날짜 충돌은 미확인으로 처리한다. 최대 30개 통합 결과 반환. recent_allowed_hint_count는 허용 도메인 및 최근 메타데이터 힌트 수이고 실제 최신성·일치·권리 검증 수가 아니다. 실제 사진은 자동 저장하지 않는다.
2. collect_with_fallback(candidates, target=8, job_id='', authorized_sources=False): 검토 완료한 후보 최대 30개에서 C01~C10 슬롯을 순서대로 채운다. target 6~10. 각 후보는 url, source_page, rights_evidence, capture_date(YYYY-MM-DD, 최근 30일), event_evidence 필수; license, credit 선택. 공식 페이지 discover_images 결과도 검토 후 후보로 제출할 수 있다. 도구가 날짜나 이용 허락 근거 자체의 진위를 보증하지 않는다. 입력 승인 없이 요청하지 않는다. 기존 성공 파일은 보존하며 과거/검토 근거 없는 기존 작업과 혼합하지 않는다.

동일 후보의 URL 변형 중복, 기존 요청 URL, 미등록 호스트, cooldown 호스트는 건너뛴다. HTTP 401/403/451은 해당 호스트를 1800초 제한한다. 429/503은 기존 Retry-After를 존중한다. 슬롯당 실제 네트워크 2회 상한, 공유 45초 배치 예산(진행 중 네트워크 호출에 따라 초과 가능), 작업 2개 제한을 유지한다. 슬롯 시도 한도 소진 시 중단하며 새 작업을 생성해 제한을 재설정하지 않는다. 후보가 부족하거나 예산이 종료되면 부분 결과와 stop_reason을 반환한다. 재개 가능한 경우 기존 job_id로 이어서 요청한다.

## 검증

로컬: 기존 테스트 23개 + 신규 9개 = 32개 통과. 기존 테스트의 Pillow 경고 1개. 가짜 HTTP 응답, 가짜 시계 및 합성 이미지 사용. Python 문법 컴파일 성공. 로컬 환경에 MCP 패키지가 없어 실제 FastMCP 서버 실행과 운영 API 연결은 검증하지 않았다. Render 배포 후 check_environment의 version=1.5-beta, hybrid_search=true, approved_candidate_fallback=true 및 도구 2개 등록 여부를 확인한다. 실제 검색/다운로드는 이후 검증한다.

유료 API/외부 패키지 추가 없음. 최신 연예인 사진 수량을 보장하지 않으며, Openverse와 Wikimedia가 동일 원본을 색인하는 경우 독립적인 공급처로 계산하지 않는다. 유사 이미지(크롭/리사이즈) 전용 지각 해시는 추가하지 않았고 기존 decoded-pixel 검사는 유지한다.
