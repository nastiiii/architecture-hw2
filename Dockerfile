FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

RUN apt-get update && apt-get install -y --no-install-recommends curl openjdk-21-jre-headless && rm -rf /var/lib/apt/lists/*

RUN curl -L https://repo1.maven.org/maven2/org/openapitools/openapi-generator-cli/7.6.0/openapi-generator-cli-7.6.0.jar -o /usr/local/bin/openapi-generator-cli.jar

COPY src/openapi/openapi.yaml /gen/openapi.yaml

RUN java -jar /usr/local/bin/openapi-generator-cli.jar generate -i /gen/openapi.yaml -g python-fastapi -o /gen/out --additional-properties=packageName=generated,fastapiImplementationPackage=app.api_impl,generateSourceCodeOnly=true

RUN mkdir -p /app/generated && cp -r /gen/out/src/* /app/

COPY src/app /app/app

ENV PYTHONPATH=/app

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
