# JPY Mobile V5

1. GitHub에서 public 저장소 yen-monitor 생성 (main 브랜치).
2. ZIP 압축을 풀고 내부 파일과 폴더를 저장소 루트에 올립니다. 숨김 폴더 `.github`도 반드시 포함합니다.
3. Settings → Pages → Source: GitHub Actions. Actions 탭에서 Update JPY mobile dashboard → Run workflow 실행.
4. Settings → Pages에 표시된 주소에서 확인. 갤럭시 Chrome 메뉴 → 홈 화면에 추가/앱 설치.
5. 예약 실행: UTC 22:00 및 09:00 = KST 07:00 및 18:00. 지연 가능.

환율 Frankfurter 일별, FRED 거시지표, Google News RSS. 이벤트 및 은행 호가는 링크. 실시간/예측 아님. 공개 저장소에 회사 기밀을 올리지 마세요. 환전 입력과 일지는 브라우저 로컬 저장.

UI 수정: site/index.html. 수집 수정: collect.py. 예약 수정: .github/workflows/update.yml. 동일 주소 유지.

V5: 뉴스 섹션 상단 요약하기 버튼. 현재 게시된 snapshot을 다시 조회하여 환율 변화, 시장 지표, 한국어/영어 RSS 제목 이슈를 규칙 기반으로 정리합니다. 기사 본문/생성형 AI 요약은 아닙니다. API 키 불필요. 기존 저장소에서는 site/index.html 및 collect.py를 교체하면 됩니다.
