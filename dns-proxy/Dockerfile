FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY db.py import_lists.py proxy.py ./

EXPOSE 5354/udp 5354/tcp

CMD ["python", "-u", "proxy.py"]
