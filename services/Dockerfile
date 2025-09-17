FROM python:3.12-slim
WORKDIR /app
COPY main_server.py .
RUN pip install flask numpy requests
EXPOSE 5000
CMD ["python", "main_server.py"]