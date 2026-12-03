FROM alpine:3.22
RUN apk add --no-cache python3 py3-paho-mqtt kmod ca-certificates
COPY monitor.py /monitor.py
CMD ["python3", "-u", "/monitor.py"]
