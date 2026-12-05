FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      texlive-latex-base texlive-latex-extra texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*
ENV openin_any=p openout_any=p shell_escape=f
RUN useradd --create-home tex
USER tex
WORKDIR /work