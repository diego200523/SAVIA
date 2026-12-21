"""Recepción e inspección de PDFs en un directorio temporal privado."""

import hashlib
import os
import re
import secrets
import shutil
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

MAX_PDF_BYTES = 5 * 1024 * 1024
BASE_QUOTA_BYTES = 50 * 1024 * 1024
MAX_STUDENT_FILES = 100


class PDFRejected(Exception):
    pass


class ScanUnavailable(Exception):
    pass


@dataclass(frozen=True)
class VerifiedPDF:
    digest: str
    engine: str


def pdf_filename(filename):
    raw = re.split(r"[/\\]", filename or "")[-1]
    if not raw.lower().endswith(".pdf"):
        raise PDFRejected("Adjunta un archivo con extensión PDF.")
    root = unicodedata.normalize("NFKC", raw[:-4])
    safe = "".join(ch if ch.isalnum() or ch in " -_." else "_" for ch in root).strip(
        " ."
    )
    return (safe[:180].strip(" .") or "entrega") + ".pdf"


def validate_signature(payload):
    if not payload or len(payload) > MAX_PDF_BYTES:
        raise PDFRejected("Adjunta un archivo PDF de hasta 5 MB.")
    if not re.match(rb"%PDF-(?:1\.[0-7]|2\.0)(?:\r|\n|\s)", payload[:16]):
        raise PDFRejected("El archivo no tiene una firma PDF válida.")
    if not re.search(rb"%%EOF[ \t\r\n\x0c]*\Z", payload[-2048:]):
        raise PDFRejected("El PDF está incompleto o contiene datos añadidos al final.")


def scanner_command(path):
    engine = os.environ.get(
        "SAVIA_PDF_SCAN_ENGINE", "defender" if os.name == "nt" else "clamav"
    ).lower()
    configured = os.environ.get("SAVIA_PDF_SCANNER")
    if engine == "defender":
        if configured:
            scanner = Path(configured)
        else:
            platform = (
                Path(os.environ.get("ProgramData", r"C:\ProgramData"))
                / "Microsoft"
                / "Windows Defender"
                / "Platform"
            )
            options = sorted(
                (
                    candidate
                    for candidate in platform.glob("*/MpCmdRun.exe")
                    if re.match(r"^\d+\.", candidate.parent.name)
                ),
                key=lambda candidate: tuple(
                    int(number) for number in re.findall(r"\d+", candidate.parent.name)
                ),
                reverse=True,
            )
            scanner = (
                options[0]
                if options
                else Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
                / "Windows Defender"
                / "MpCmdRun.exe"
            )
        args = ["-Scan", "-ScanType", "3", "-File", str(path), "-DisableRemediation"]
    elif engine == "clamav":
        scanner = Path(configured or shutil.which("clamscan") or "")
        args = ["--no-summary", "--infected", str(path)]
    else:
        raise ScanUnavailable("El motor antimalware de SAVIA no está configurado.")
    if not scanner.is_absolute() or not scanner.is_file():
        raise ScanUnavailable("El motor antimalware de SAVIA no está disponible.")
    return engine, [str(scanner), *args]


def run_checked(command, timeout, workdir):
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        return subprocess.run(
            command,
            cwd=workdir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=flags,
            check=False,
        ).returncode
    except (OSError, subprocess.TimeoutExpired):
        raise ScanUnavailable(
            "No se pudo completar la inspección del PDF. Intenta nuevamente."
        ) from None


def verify_pdf(payload):
    validate_signature(payload)
    digest = hashlib.sha256(payload).hexdigest()
    try:
        with TemporaryDirectory(prefix="savia-pdf-") as folder:
            path = Path(folder) / (secrets.token_hex(16) + ".pdf")
            path.write_bytes(payload)
            engine, command = scanner_command(path)
            result = run_checked(command, 30, folder)
            if result != 0:
                if engine == "clamav" and result == 1:
                    raise PDFRejected(
                        "El análisis antimalware detectó contenido peligroso."
                    )
                raise ScanUnavailable(
                    "El antimalware no pudo certificar el PDF. Intenta con otro archivo o contacta a Administración."
                )
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ScanUnavailable(
                    "El archivo cambió durante el análisis. Vuelve a adjuntarlo."
                )
            inspector = Path(__file__).with_name("pdf_inspect.py").resolve()
            result = run_checked(
                [sys.executable, "-E", "-s", str(inspector), str(path)], 25, folder
            )
            if result == 2:
                raise PDFRejected(
                    "El documento PDF está dañado, cifrado o contiene elementos no permitidos."
                )
            if result != 0:
                raise ScanUnavailable(
                    "No se pudo completar la inspección estructural del PDF."
                )
            return VerifiedPDF(digest, engine)
    except OSError:
        raise ScanUnavailable(
            "No se pudo acceder al archivo durante la inspección."
        ) from None
