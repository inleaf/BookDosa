# Python 3.9 Slim 베이스 이미지 사용
FROM python:3.9-slim

# 작업 디렉토리 설정
WORKDIR /app

# 의존성 파일 복사 및 설치
COPY requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# 프로젝트 파일 복사
COPY . .

# Google Cloud 서비스 계정 JSON 파일 경로 설정
ENV GOOGLE_APPLICATION_CREDENTIALS="/app/service-account.json"

# 애플리케이션 포트 노출
EXPOSE 8080

# Flask 앱 실행 (Flask 파일 이름에 맞게 수정)
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "2", "--timeout", "120", "bookdosa_v2:app"]
