# Jizen on Cloud Run. Build/deploy: ./deploy_jizen.sh
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ITSUMONO_NO_DOTENV=1 TZ=Asia/Tokyo
RUN useradd --create-home app
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY itsumono ./itsumono
COPY jizen ./jizen
RUN mkdir -p logs && chown -R app:app /app
USER app
EXPOSE 8080
CMD exec uvicorn --factory jizen.app:create_app --host 0.0.0.0 --port ${PORT:-8080}
