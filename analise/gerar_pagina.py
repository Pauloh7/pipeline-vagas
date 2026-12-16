"""Embute data/analise/compatibilidade.json em analise/pagina.html.

Uso: python -m analise.gerar_pagina data/analise/compatibilidade.json data/analise/radar_vagas.html

A página gerada contém o perfil (habilidades do currículo) e fica em data/,
fora do git. Sem custo: não chama nenhuma API.
"""
import json
import sys
from pathlib import Path

MODELO = Path(__file__).with_name("pagina.html")


def gerar(origem: str, destino: str) -> Path:
    dados = json.loads(Path(origem).read_text(encoding="utf-8"))
    foco = Path(origem).with_name("foco_himalayas.json")  # analise.busca_foco, se existir
    if foco.exists():
        dados["foco"] = json.loads(foco.read_text(encoding="utf-8"))
    ampla = Path(origem).with_name("busca_ampla.json")  # analise.busca_ampla, se existir
    if ampla.exists():
        dados["ampla"] = json.loads(ampla.read_text(encoding="utf-8"))
    # "</" dentro de <script> fecharia a tag; escapar mantém o JSON igual ao ler
    bruto = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    html = MODELO.read_text(encoding="utf-8").replace("__DADOS__", bruto)
    saida = Path(destino)
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(html, encoding="utf-8")
    return saida


if __name__ == "__main__":
    p = gerar(sys.argv[1], sys.argv[2])
    print(p, p.stat().st_size // 1024, "KB")
