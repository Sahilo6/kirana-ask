# Kirana Ask as ONE image: it runs in the codespace now, and on Lambda from Lab P3.
# On Lambda, the Lambda Web Adapter (an extension) turns each Lambda call into a normal
# HTTP request to uvicorn on port 8080. Anywhere else, the adapter is simply never started.

FROM public.ecr.aws/docker/library/python:3.12-slim

COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:0.9.1 /lambda-adapter /opt/extensions/lambda-adapter

# PORT: where uvicorn listens. READINESS_CHECK_PATH: the adapter waits for a 200 here first.
# HOME=/tmp: on Lambda, only /tmp can be written to.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080 \
    AWS_LWA_PORT=8080 \
    AWS_LWA_READINESS_CHECK_PATH=/api/health \
    HOME=/tmp

WORKDIR /srv

# Libraries first, code second: while only the code changes, Docker reuses this slow layer.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app/ app/
COPY data/kirana_sales.csv data/kirana_sales.csv

# Not root: a break-in to the app is not a break-in as root.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin kirana
USER 10001

EXPOSE 8080
# 0.0.0.0, not 127.0.0.1: inside a container, 127.0.0.1 cannot be reached from outside.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
