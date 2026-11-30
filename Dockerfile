FROM python:3.12-alpine
WORKDIR /app
COPY serve_queue.py /app/serve_queue.py
ENV DATA_DIR=/data PORT=8899
EXPOSE 8899
CMD ["python3", "/app/serve_queue.py"]
