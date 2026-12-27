# Keep this tag equal to the playwright version in requirements.txt: the image ships that version's browser.
FROM mcr.microsoft.com/playwright/python:v1.63.0-noble

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=pwuser . .
RUN chown pwuser /app
USER pwuser

ENV HEADLESS=true PORT=8000
EXPOSE $PORT
CMD exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}
