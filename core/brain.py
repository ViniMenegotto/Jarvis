"""
Cérebro conversacional do JARVIS: fala com a API da OpenAI e mantém o
histórico da conversa em memória durante a sessão.
"""

import json
import os

from config import settings
from config.persona import build_system_prompt


class Brain:
    def __init__(self):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "OPENAI_API_KEY não encontrada. Copie .env.example para .env "
                "e preencha a sua chave."
            )

        self._api_key = api_key
        self._client = None          # criado sob demanda (ver _obter_cliente)
        self.model = os.getenv("OPENAI_MODEL", settings.FALLBACK_MODEL)

        # A mensagem 'system' (personalidade) fica fixa; nunca é descartada.
        self._system = {"role": "system", "content": build_system_prompt()}
        self._history: list[dict] = []

    def _obter_cliente(self):
        """
        Cria o cliente OpenAI na PRIMEIRA vez que é preciso.

        O `import openai` leva ~60s no boot desta máquina (disco frio). Fazê-lo
        aqui, e não no início, tira esse peso da inicialização: a wake word arma
        muito mais rápido e o custo do import cai na 1ª pergunta ao GPT (quando
        você já está esperando uma resposta).
        """
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(api_key=self._api_key)
        return self._client

    def think(self, user_text: str, context: str = "") -> str:
        """
        Envia a fala do usuário + histórico e devolve a resposta do JARVIS.

        `context` (opcional) traz memórias relevantes da vault do Obsidian;
        é injetado como uma mensagem de sistema só desta vez (não vira histórico).
        """
        self._history.append({"role": "user", "content": user_text})
        self._trim_history()

        messages = [self._system]
        if context:
            messages.append({
                "role": "system",
                "content": (
                    "Use as anotações abaixo do próprio usuário como memória, se "
                    "forem úteis para responder. Se não forem, ignore-as e não as "
                    "mencione.\n\n" + context
                ),
            })
        messages += self._history

        try:
            resp = self._obter_cliente().chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=settings.TEMPERATURE,
                max_tokens=settings.MAX_TOKENS,
            )
            answer = (resp.choices[0].message.content or "").strip()
        except Exception as exc:  # noqa: BLE001 - queremos degradar com elegância
            # Não deixamos a UI travar por erro de rede/API.
            return f"Perdão, {settings.USER_TITLE}, tive um problema ao pensar: {exc}"

        self._history.append({"role": "assistant", "content": answer})
        return answer

    def extract_json(self, instruction: str, text: str) -> dict:
        """
        Extração estruturada: pede ao modelo um JSON a partir de `text`,
        sem persona nem histórico. Devolve dict (ou {} se falhar).
        Usado, por ex., para interpretar datas ao criar um evento.
        """
        try:
            resp = self._obter_cliente().chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": text},
                ],
                temperature=0,
                response_format={"type": "json_object"},
            )
            return json.loads(resp.choices[0].message.content or "{}")
        except Exception:  # noqa: BLE001
            return {}

    def reset(self) -> None:
        """Esquece a conversa atual (mantém a personalidade)."""
        self._history.clear()

    def esquecer_ultima(self) -> bool:
        """
        Remove a última troca (resposta do JARVIS + pergunta do usuário) do
        histórico — usado no "esquece o que eu disse". True se removeu algo.
        """
        removeu = False
        if self._history and self._history[-1]["role"] == "assistant":
            self._history.pop()
            removeu = True
        if self._history and self._history[-1]["role"] == "user":
            self._history.pop()
            removeu = True
        return removeu

    def _trim_history(self) -> None:
        """Mantém a memória dentro do limite, preservando as mensagens recentes."""
        limit = settings.MAX_HISTORY_MESSAGES
        if len(self._history) > limit:
            self._history = self._history[-limit:]
