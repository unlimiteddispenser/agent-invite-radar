# 🎟️ 에이전트 초대 코드 레이더 (vooy · 키링)

vooy와 키링(Keyring) 초대 코드·링크를 실시간으로 모아 보고, 키링 초대 링크의 잔여 자리/마감 여부를 자동 확인하는 웹 앱입니다.

## Render 무료 배포 방법 (1분)
1. [Render](https://render.com)에 GitHub 계정으로 로그인합니다.
2. **New + → Web Service**를 선택하고 이 GitHub 저장소를 연결합니다.
3. 설정이 자동으로 잡히거나(`render.yaml` 포함), 아래 값으로 확인 후 **Deploy**를 누르면 무료 공개 URL이 생성됩니다.
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn app:app --bind 0.0.0.0:$PORT`
