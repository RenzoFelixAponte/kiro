"""Modelo de lenguaje para redactar el SMS de emergencia (NVIDIA NIM, API compatible con OpenAI).

La clave se lee solo de la variable de entorno NVIDIA_API_KEY. Nunca va en el código ni en los archivos del repo.
Sin clave, el sistema no usa IA y devuelve la plantilla.
"""
import os
import ssl

import httpx
import truststore

URL_NVIDIA = "https://integrate.api.nvidia.com/v1/chat/completions"
MODELO_POR_DEFECTO = "nvidia/nemotron-3.5-bolt-e4b"


class ModeloNvidia:
    def __init__(self, clave: str, modelo: str = MODELO_POR_DEFECTO) -> None:
        self._clave = clave
        self._modelo = modelo

    def completar(self, instruccion: str) -> str | None:
        """Devuelve el texto del modelo, o None si la llamada falla. Nunca lanza error hacia el panel."""
        try:
            cliente = httpx.Client(verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT), timeout=8)
            r = cliente.post(URL_NVIDIA, headers={"Authorization": f"Bearer {self._clave}"}, json={
                "model": self._modelo,
                "messages": [{"role": "user", "content": instruccion}],
                "max_tokens": 120,
                "temperature": 0.2,
            })
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            return None


def modelo_desde_entorno() -> ModeloNvidia | None:
    clave = os.getenv("NVIDIA_API_KEY", "").strip()
    if not clave:
        return None
    return ModeloNvidia(clave, os.getenv("AGENTE_MODELO_IA", MODELO_POR_DEFECTO))
