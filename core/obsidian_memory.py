"""
Memória do JARVIS via Obsidian.

Uma vault do Obsidian é apenas uma pasta de arquivos Markdown (.md). Este
módulo dá ao JARVIS três poderes sobre essa pasta:

  1) SALVAR  — grava memórias novas em Jarvis/Memórias/AAAA-MM-DD.md
               (só escreve dentro da subpasta do Jarvis; nunca toca no resto).
  2) BUSCAR  — varre a vault INTEIRA (suas notas + as memórias dele) e acha
               as notas mais relevantes para uma pergunta.
  3) CONTEXTO — formata os melhores trechos para injetar no prompt do GPT,
                dando ao JARVIS memória persistente entre sessões.

Sem dependências novas: é tudo leitura/escrita de arquivo + busca por
palavras-chave (rápido e offline). Dá para evoluir para embeddings depois.
"""

import os
import re
import unicodedata
from datetime import datetime

from config import settings

# Palavras muito comuns que não ajudam a rankear a busca.
_STOPWORDS = {
    "a", "o", "os", "as", "de", "da", "do", "das", "dos", "e", "é", "que",
    "em", "no", "na", "um", "uma", "para", "por", "com", "se", "meu", "minha",
    "eu", "você", "voce", "ele", "ela", "isso", "qual", "quais", "sobre",
    "me", "the", "of", "to", "and", "jarvis", "anote", "lembre", "lembra",
    "guarde", "guardar", "anota", "diga", "fala", "sabe", "onde", "quando",
}


def _norm(s: str) -> str:
    """Minúsculas sem acento, para comparar/pesquisar de forma tolerante."""
    nfkd = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _tokens(s: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", _norm(s)) if t not in _STOPWORDS
            and len(t) > 2]


def _autodetect_vault() -> str | None:
    """Lê o obsidian.json do sistema e devolve a vault marcada como aberta."""
    cfg = os.path.join(
        os.environ.get("APPDATA", ""), "obsidian", "obsidian.json"
    )
    if not os.path.isfile(cfg):
        return None
    try:
        import json
        with open(cfg, encoding="utf-8") as f:
            vaults = json.load(f).get("vaults", {})
        # Prioriza a que está com "open": true.
        opened = [v["path"] for v in vaults.values() if v.get("open")]
        if opened:
            return opened[0]
        if vaults:
            return next(iter(vaults.values()))["path"]
    except Exception:  # noqa: BLE001
        return None
    return None


class ObsidianMemory:
    def __init__(self):
        self.enabled = settings.MEMORY_ENABLED
        self.vault = settings.OBSIDIAN_VAULT_PATH or (_autodetect_vault() or "")

        if not self.enabled:
            return
        if not self.vault or not os.path.isdir(self.vault):
            print(f"[MEM] Vault do Obsidian não encontrada: {self.vault!r} — "
                  "memória desligada. Ajuste OBSIDIAN_VAULT_PATH em settings.")
            self.enabled = False
            return

        self.jarvis_dir = os.path.join(self.vault, settings.OBSIDIAN_JARVIS_FOLDER)
        self.mem_dir = os.path.join(self.jarvis_dir, "Memórias")
        os.makedirs(self.mem_dir, exist_ok=True)

    # ------------------------------------------------------------------ salvar
    def save_memory(self, text: str, tags: list[str] | None = None) -> str:
        """Grava uma memória na nota do dia. Devolve o caminho relativo salvo."""
        if not self.enabled or not text.strip():
            return ""

        now = datetime.now()
        note = os.path.join(self.mem_dir, f"{now:%Y-%m-%d}.md")
        new_file = not os.path.exists(note)

        tag_str = " ".join(f"#{t}" for t in (tags or [])) or "#memória"
        linha = f"- **{now:%H:%M}** — {text.strip()}  {tag_str}\n"

        with open(note, "a", encoding="utf-8") as f:
            if new_file:
                f.write(f"---\ntipo: memória-jarvis\ndata: {now:%Y-%m-%d}\n---\n\n")
                f.write(f"# Memórias de {now:%d/%m/%Y}\n\n")
            f.write(linha)

        return os.path.relpath(note, self.vault)

    # ------------------------------------------------------------------ buscar
    def search(self, query: str, k: int | None = None) -> list[dict]:
        """
        Procura nas notas .md da vault inteira e devolve as k mais relevantes:
        [{"title", "path", "snippet", "score"}], já ordenadas.
        """
        if not self.enabled:
            return []
        k = k or settings.MEMORY_CONTEXT_COUNT
        qtokens = _tokens(query)
        if not qtokens:
            return []

        resultados = []
        for path in self._iter_md_files():
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    conteudo = f.read()
            except Exception:  # noqa: BLE001
                continue

            norm = _norm(conteudo)
            title = os.path.splitext(os.path.basename(path))[0]
            norm_title = _norm(title)

            score = 0
            for t in qtokens:
                score += norm.count(t)              # ocorrências no corpo
                if t in norm_title:
                    score += 5                       # bônus se está no título
            if score <= 0:
                continue

            resultados.append({
                "title": title,
                "path": os.path.relpath(path, self.vault),
                "snippet": self._snippet(conteudo, qtokens),
                "score": score,
            })

        resultados.sort(key=lambda r: r["score"], reverse=True)
        return resultados[:k]

    def recall_context(self, query: str) -> str:
        """Monta um bloco de contexto com as notas relevantes, para o GPT."""
        hits = self.search(query)
        if not hits:
            return ""
        partes = ["[Memórias relevantes das notas do Obsidian do usuário]"]
        for h in hits:
            partes.append(f"- ({h['title']}) {h['snippet']}")
        return "\n".join(partes)

    # ------------------------------------------------------------------ helpers
    def _iter_md_files(self):
        ignore = set(settings.MEMORY_IGNORE_DIRS)
        for root, dirs, files in os.walk(self.vault):
            dirs[:] = [d for d in dirs if d not in ignore]
            for name in files:
                if name.lower().endswith(".md"):
                    yield os.path.join(root, name)

    def _snippet(self, conteudo: str, qtokens: list[str]) -> str:
        """Devolve um trecho em volta da primeira palavra-chave encontrada."""
        norm = _norm(conteudo)
        pos = -1
        for t in qtokens:
            pos = norm.find(t)
            if pos != -1:
                break
        if pos == -1:
            pos = 0
        half = settings.MEMORY_SNIPPET_CHARS // 2
        ini = max(0, pos - half)
        fim = min(len(conteudo), pos + half)
        trecho = conteudo[ini:fim].strip().replace("\n", " ")
        trecho = re.sub(r"\s+", " ", trecho)
        return ("…" if ini > 0 else "") + trecho + ("…" if fim < len(conteudo) else "")
