FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUNBUFFERED=1
ENV BW_DB_PATH=/app/data/blackwolf_school.db
ENV BW_SESSION_TTL_HOURS=168
ENV BW_OPEN_REGISTRATION=1
EXPOSE 3000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-3000}"]
