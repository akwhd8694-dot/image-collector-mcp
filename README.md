# IMAGE MCP V1.0 beta (개인 테스트용)
기존 저장소 루트에 5개 파일을 업로드한다. Render Environment에 MCP_PATH_TOKEN(32자 이상의 무작위 영문/숫자/언더바/하이픈), IMAGE_ALLOWED_HOSTS(허용할 실제 이미지 호스트를 쉼표로 구분)를 설정한다. 기본 허용 호스트는 upload.wikimedia.org. 사용 허락된 이미지 호스트만 추가한다. 토큰은 비밀번호처럼 보관하고 채팅/스크린샷/GitHub에 노출하지 않는다. URL 경로 방식은 제한적인 개인 베타 접근 제어이며 OAuth 대체가 아니다. 호스팅/클라이언트 로그 노출 가능성이 있으므로 민감한 원고나 개인정보를 전달하지 않는다. 운영 배포에는 OAuth 등 정식 인증 필요.
Build: pip install -r requirements.txt
Start: python server.py
Health: /health
연결: 실제 HTTPS 서버 주소/mcp/뒤에 MCP_PATH_TOKEN 값 (인증 없음 선택). 기존 /mcp 경로는 비활성화된다. 새 연결 또는 기존 설정 수정이 필요하다.
도구: ping, test_download, collect_images, preview_image, create_blog_zip.
먼저 ping 및 test_download, 사용자 ZIP 다운로드 확인. 다음 사용 허락된 URL을 collect_images에 전달해 이미지 저장 검증. C01~C05/P01~P03을 사용하고 preview_image로 실제 사진 검토, 제품 교차검증은 별도로 수행. create_blog_zip에 job_id와 원고/키워드/검증로그 전달. 원고의 이미지 표기는 [이미지 C01 — 05_연예인사진/C01.jpg] 형식.
ZIP은 메모리에만 저장되며 20분 또는 새로운 수집 작업/서버 재시작까지 유지. 다운로드 링크 자체가 접근 권한이므로 공유하지 않는다. 최대 8장, 5MB/장, 합계 20MB, 1200만 픽셀, 승인 호스트만 HTTPS 다운로드. 리디렉션/접근 제한 우회 금지. 비공개 IP 거부 및 TLS 호스트 검증. 중복은 동일 픽셀만 자동 검출; 크롭/리사이즈 중복은 시각 확인 필요. 제품 일치, 권리 확인, Chat 미리보기 지원, 실제 클라우드 동작은 별도 확인 필요. 실패 시 서버 로그와 도구 응답 확인. 테스트 후 사용하지 않으면 서버를 중지한다.
