# IMAGE MCP TEST v0.1

고정된 공개 예제 JPEG 한 장을 실제 외부 서버에서 받아 검사하고 ZIP으로 반환하는 연결 검증용입니다. 임의 URL, 개인 정보, 블로그 원고 입력을 받지 않습니다. 인증 없는 공개 테스트이므로 운영용으로 사용하지 마세요.

## Render 설정
- Runtime: Python
- Build Command: pip install -r requirements.txt
- Start Command: python server.py
- Health Check Path: /health
- Render가 제공하는 PORT 및 RENDER_EXTERNAL_URL 사용
- ChatGPT MCP 주소: 배포된 실제 HTTPS 주소 뒤 /mcp
- 인증 없음 옵션이 계정에 표시되는 경우에만 공개 테스트 서버 연결

## 테스트
1. 실제 서비스 주소 뒤 /health를 열어 status: ok 확인
2. ChatGPT에 MCP 연결 후 ping 호출
3. test_download 호출. status: ok일 때만 다운로드 링크 사용
4. ZIP 압축 해제 후 TEST01.jpg 열기 및 로그 확인

캐시는 메모리에만 존재하며 재시작 시 사라집니다. 실패 시 60초 후 재시도 가능. 공개 테스트가 끝나면 서비스를 중지하세요. 실제 블로그 운영에는 인증, 출처 허용 목록, 안전한 URL 검증, 용량 제한, 비공개 저장소, 만료 링크를 추가해야 합니다.
