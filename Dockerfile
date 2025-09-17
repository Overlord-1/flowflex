FROM python:3.12-slim
WORKDIR /app
COPY graph_server.py .
RUN pip install flask requests numpy docker networkx flask-cors
CMD ["python", "graph_server.py"]