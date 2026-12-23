# 공모주 가계부
로그인 없이 쓰는 공모주 일정 달력과 수익 가계부입니다. 기록은 쓰는 사람의 브라우저에만 저장됩니다.

## 켜는 방법
1. Settings > Pages > Source를 **GitHub Actions**로 바꿉니다.
2. opendart.fss.or.kr에서 인증키를 받아 Settings > Secrets and variables > Actions에 `DART_API_KEY`로 저장합니다. 파일에는 절대 적지 마세요.
3. Actions > 일정 업데이트와 배포 > Run workflow를 누릅니다.

## 상장일 직접 넣기
DART 요약 정보에는 상장일이 없습니다. `manual.json`에 적으면 다음 실행 때 반영됩니다.
`{"제이앤티지": {"listing": "2027-01-25", "listingEst": false}}`
