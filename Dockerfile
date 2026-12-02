# Hugging Face Docker Space (CPU basic: 2 vCPU, 16 GB RAM) or any container host.
FROM python:3.12-slim
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1 HOME=/home/user PATH=/home/user/.local/bin:$PATH
RUN useradd -m -u 1000 user
WORKDIR /home/user/app
COPY --chown=user pyproject.toml README.md ./
COPY --chown=user src ./src
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch \
 && pip install ".[tabpfn]"
COPY --chown=user . .
RUN pip install --no-deps .
USER user
EXPOSE 7860
CMD ["streamlit", "run", "app/streamlit_app.py", "--server.port=7860", "--server.address=0.0.0.0"]
