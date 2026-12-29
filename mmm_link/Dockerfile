ARG BUILD_FROM
FROM $BUILD_FROM
RUN apk add --no-cache python3 py3-aiohttp
COPY link.py /link.py
CMD ["python3", "-u", "/link.py"]
