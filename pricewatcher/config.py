import os
from pathlib import Path


def carregar_env(caminho: Path = Path(".env")) -> None:
    """Lê um .env simples (CHAVE=valor) para as variáveis de ambiente."""
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            chave, valor = linha.split("=", 1)
            os.environ.setdefault(chave.strip(), valor.strip().strip("\"'"))
