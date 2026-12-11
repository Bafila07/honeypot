FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home app
COPY honeytrap honeytrap
COPY dashboard.py .
COPY .streamlit .streamlit
RUN mkdir /app/data && chown -R app:app /app/data
USER app
ENV HONEYTRAP_DATA=/app/data PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "-m", "honeytrap.server"]
