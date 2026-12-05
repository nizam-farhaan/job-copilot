FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends \
      texlive-latex-base texlive-latex-extra texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*
# Paranoid TeX file access for untrusted .tex. Set AFTER the install: with it set,
# fmtutil can't write formats to /var/lib/texmf and the apt step fails.
ENV openin_any=p openout_any=p shell_escape=f
RUN useradd --create-home app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
USER app
EXPOSE 8080
# exec: streamlit becomes PID 1's child-free process and receives Cloud Run's SIGTERM
CMD ["sh", "-c", "exec streamlit run app.py --server.port=${PORT:-8080} --server.address=0.0.0.0 --server.headless=true --server.maxUploadSize=2 --server.fileWatcherType=none --browser.gatherUsageStats=false"]
