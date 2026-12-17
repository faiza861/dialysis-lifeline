# Not tested by the author (no Docker in the build environment): treat as a starting point.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
ENV TZ=UTC PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --system --create-home dl && mkdir /data && chown dl /data
USER dl
VOLUME /data
EXPOSE 8000
# Put your own region file, certificate and key in a mounted folder. See DEPLOYMENT.md.
ENTRYPOINT ["python", "app.py", "--data-dir", "/data", "--live", "--host", "0.0.0.0"]
CMD ["--region", "/config/region.json", "--cert", "/config/cert.pem", "--key", "/config/key.pem", "--allowed-host", "localhost"]
