# Build command: docker build -t blk-hacking-ind-charant-k .
# Debian slim provides a secure, small Linux base image with broad Python wheel support.
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app

EXPOSE 6477

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "6477"]

