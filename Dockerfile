# Portable alternative to render.yaml — works on Railway, Fly.io, Cloud Run,
# and HuggingFace Spaces (sdk: docker). Build from the repo root:
#   docker build -t refund-agent .
#   docker run -p 8000:8000 -e GROQ_API_KEY=gsk_... refund-agent

FROM python:3.12-slim

WORKDIR /app

# Copy requirements first so pip layer caches across code edits.
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend ./backend
COPY frontend ./frontend

# main.py resolves ../frontend from its own location, so run from backend/.
WORKDIR /app/backend

# Most platforms inject PORT; 8000 is the local fallback.
ENV PORT=8000
EXPOSE 8000

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
