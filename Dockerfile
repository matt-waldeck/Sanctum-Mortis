FROM python:3.13-slim

WORKDIR /app
COPY server ./server
COPY static ./static

# Standard library only: nothing to pip install.
RUN chmod -R a+rX /app && useradd --system --no-create-home vigil
USER vigil

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8080
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/healthz', timeout=2)"

CMD ["python", "-m", "server"]
