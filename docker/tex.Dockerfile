# Dev-only TeX runner: the same TeX Live packages as the production image, nothing else.
# Build (no context needed):  docker build -t job-copilot-tex - < docker/tex.Dockerfile
# copilot/latex/compile.py uses it when pdflatex is not on PATH (runs with --network none).
FROM python:3.12-slim
ENV openin_any=p openout_any=p shell_escape=f
RUN apt-get update && apt-get install -y --no-install-recommends \
      texlive-latex-base texlive-latex-extra texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home tex
USER tex
WORKDIR /work
