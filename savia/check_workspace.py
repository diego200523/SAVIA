"""Comprueba que el proyecto no incluya bases, respaldos o claves privadas."""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
IGNORED = {
    ".venv",
    "__pycache__",
    ".git",
    "instance",
    "node_modules",
    ".ruff_cache",
    ".agents",
    ".codex",
}
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(
        r"(?i)(?:SAVIA_MFA_KEY|SAVIA_SMTP_PASSWORD)\s*[:=]\s*['\"][A-Za-z0-9_+/=-]{16,}['\"]"
    ),
    re.compile(
        r"(?i)(?:api[_-]?key|access[_-]?token)\s*[:=]\s*['\"][A-Za-z0-9_+/=-]{32,}['\"]"
    ),
)
SENSITIVE_SUFFIXES = {
    ".bak",
    ".trn",
    ".mdf",
    ".ldf",
    ".db",
    ".sqlite",
    ".key",
    ".pfx",
    ".pem",
}


def main():
    issues = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(
            part in IGNORED for part in path.relative_to(ROOT).parts
        ):
            continue
        if path.name in (".env",) or path.suffix.lower() in SENSITIVE_SUFFIXES:
            issues.append(str(path.relative_to(ROOT)))
            continue
        if (
            path.suffix.lower()
            not in (
                ".py",
                ".sql",
                ".js",
                ".html",
                ".css",
                ".md",
                ".txt",
                ".yml",
                ".yaml",
            )
            or path.name == "check_workspace.py"
        ):
            continue
        content = path.read_text(encoding="utf-8")
        if any(pattern.search(content) for pattern in SECRET_PATTERNS):
            issues.append(str(path.relative_to(ROOT)))
    if issues:
        raise SystemExit(
            "Revisar archivos potencialmente sensibles: " + ", ".join(issues)
        )
    print("OK: no se detectaron respaldos, bases ni claves privadas en el proyecto.")


if __name__ == "__main__":
    main()
