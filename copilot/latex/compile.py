"""Safe pdflatex compile of untrusted .tex.

Controls (do not loosen): a pre-scan that refuses dangerous primitives, then
`-no-shell-escape`, paranoid file access (`openin_any=p openout_any=p`), an
isolated temp folder and a timeout.

Runner: local `pdflatex` when on PATH (production image); otherwise, for local
development only, the same command inside the `job-copilot-tex` Docker image
with no network. Set COPILOT_TEX_RUNNER=local|docker to force one.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pypdf import PdfReader

from copilot.config import settings
from copilot.latex.parser import strip_comments

TEX_IMAGE = os.environ.get("COPILOT_TEX_IMAGE", "job-copilot-tex")
PDFLATEX_ARGS = ["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
                 "-no-shell-escape", "main.tex"]
SAFE_ENV = {"openin_any": "p", "openout_any": "p", "shell_escape": "f"}

_FORBIDDEN = [
    (r"\\write\s*1\s*8", "\\write18"),
    (r"\\immediate\s*\\write", "\\immediate\\write"),
    (r"\\openin(?![A-Za-z])", "\\openin"),
    (r"\\openout(?![A-Za-z])", "\\openout"),
    (r"\\catcode(?![A-Za-z])", "\\catcode"),
    (r"\\directlua(?![A-Za-z])", "\\directlua"),
    (r"\\(?:@@input|InputIfFileExists|verbatiminput|lstinputlisting|import|subimport)"
     r"(?![A-Za-z])", "file inclusion"),
]
_INPUT_RE = re.compile(r"\\(input|include)(?![A-Za-z])\s*(\{[^}]*\})?")


@dataclass
class CompileResult:
    ok: bool
    pdf: bytes | None = None
    log: str = ""
    error_line: int | None = None
    page_count: int = 0
    reason: str | None = None
    refused: bool = False


def prescan(tex: str) -> str | None:
    """Return a refusal reason, or None if the file may be compiled."""
    body = strip_comments(tex)
    for pattern, label in _FORBIDDEN:
        if re.search(pattern, body):
            return f"refused: uses {label}"
    for m in _INPUT_RE.finditer(body):
        if m.group(1) == "input" and (m.group(2) or "").replace(" ", "") == "{glyphtounicode}":
            continue
        return f"refused: \\{m.group(1)} of another file"
    return None


_DOCKER_DIRS = [  # Docker Desktop on Windows, for shells opened before it was installed
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "DockerDesktop" / "resources" / "bin",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Docker" / "Docker" / "resources" / "bin",
]


@lru_cache(maxsize=1)
def docker_bin() -> str | None:
    found = shutil.which("docker")
    if found:
        return found
    for d in _DOCKER_DIRS:
        for name in ("docker.exe", "docker"):
            if (d / name).is_file():
                return str(d / name)
    return None


@lru_cache(maxsize=1)
def _docker_ready() -> bool:
    if not docker_bin():
        return False
    try:
        r = subprocess.run([docker_bin(), "image", "inspect", TEX_IMAGE], capture_output=True,
                           timeout=15)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def runner() -> str | None:
    mode = os.environ.get("COPILOT_TEX_RUNNER", "auto")
    if mode in ("auto", "local") and shutil.which("pdflatex"):
        return "local"
    if mode in ("auto", "docker") and _docker_ready():
        return "docker"
    return None


def tex_available() -> bool:
    return runner() is not None


def _run(workdir: Path, timeout: int) -> subprocess.CompletedProcess:
    kind = runner()
    if kind == "local":
        env = {**os.environ, **SAFE_ENV}
        return subprocess.run(PDFLATEX_ARGS, cwd=workdir, env=env, capture_output=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    if kind == "docker":
        cmd = [docker_bin(), "run", "--rm", "--network", "none", "--memory", "768m",
               "-v", f"{workdir}:/work", "-w", "/work"]
        for k, v in SAFE_ENV.items():
            cmd += ["-e", f"{k}={v}"]
        cmd += [TEX_IMAGE, "timeout", str(timeout), *PDFLATEX_ARGS]
        return subprocess.run(cmd, capture_output=True, timeout=timeout + 30,
                              stdin=subprocess.DEVNULL)
    raise RuntimeError("pdflatex is not available (install TeX Live or build the "
                       "job-copilot-tex Docker image)")


def page_count(pdf: bytes) -> int:
    return len(PdfReader(io.BytesIO(pdf)).pages)


def compile_tex(tex: str, timeout: int | None = None) -> CompileResult:
    reason = prescan(tex)
    if reason:
        return CompileResult(ok=False, reason=reason, refused=True)
    timeout = timeout or settings.compile_timeout_s
    with tempfile.TemporaryDirectory(prefix="copilot-tex-") as tmp:
        work = Path(tmp)
        (work / "main.tex").write_text(tex, encoding="utf-8", newline="\n")
        try:
            proc = _run(work, timeout)
        except subprocess.TimeoutExpired:
            return CompileResult(ok=False, reason="timeout")
        log_path = work / "main.log"
        log = log_path.read_text(encoding="latin-1") if log_path.exists() else (
            proc.stdout.decode("latin-1", "replace"))
        pdf_path = work / "main.pdf"
        pdf = pdf_path.read_bytes() if pdf_path.exists() else None
    m = re.search(r"^l\.(\d+)", log, re.MULTILINE)
    err_line = int(m.group(1)) if m else None
    if proc.returncode != 0 or pdf is None:
        if proc.returncode == 124:
            return CompileResult(ok=False, log=log, reason="timeout")
        return CompileResult(ok=False, log=log, error_line=err_line, reason="compile error")
    return CompileResult(ok=True, pdf=pdf, log=log, page_count=page_count(pdf))
