# Equiva demo server: FastAPI + the review dashboard + landing page and agent chat (/app/).
# No API key: language steps replay recorded Gemini outputs (.llm_cache/) or run in labelled FIXTURE mode.
#   docker build -t equiva . && docker run -p 7860:7860 equiva      then open http://127.0.0.1:7860
FROM python:3.12-slim

RUN useradd -m -u 1000 user
WORKDIR /home/user/app
COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=user . .
USER user

ENV PYTHONUNBUFFERED=1 \
    EQUIVA_DB=equiva.db \
    GEMINI_API_KEY= \
    GEMINI_MODEL=gemini-3.5-flash \
    EQUIVA_CONSOLE_LIVE= \
    PORT=7860
EXPOSE 7860
# Seed the synthetic demo case, then serve.
CMD python scripts/reset_demo.py && uvicorn equiva.api.main:app --host 0.0.0.0 --port ${PORT}
