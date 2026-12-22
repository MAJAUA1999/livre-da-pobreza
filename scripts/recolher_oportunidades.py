import json
import hashlib
import re
import traceback
import xml.etree.ElementTree as ET

from datetime import datetime, timezone, date
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


# CONFIGURACAO

BASE = Path(__file__).resolve().parent.parent

PASTA_DADOS = BASE / "dados"

FICHEIRO_PENDENTES = PASTA_DADOS / "pendentes.json"

PORTAL = "https://www.juventude.mjd.gov.mz"

PORTAL_LISTA = PORTAL + "/oportunidades"

RSS_REMOTO = "https://weworkremotely.com/remote-jobs.rss"

HOJE = date.today()

SESSAO = requests.Session()

SESSAO.headers.update({
    "User-Agent": "LivreDaPobrezaBot/7.0"
})


# FUNCOES GERAIS

def agora():
    return datetime.now(
        timezone.utc
    ).isoformat()


def gerar_id(url):
    return hashlib.sha256(
        url.encode("utf-8")
    ).hexdigest()[:12]


def obter_pagina(url):
    resposta = SESSAO.get(
        url,
        timeout=30
    )

    resposta.raise_for_status()

    return resposta


def limpar_texto(html):
    if not html:
        return ""

    sopa = BeautifulSoup(
        str(html),
        "html.parser"
    )

    for elemento in sopa.find_all([
        "script",
        "style",
        "nav",
        "footer",
        "noscript"
    ]):
        elemento.decompose()

    return " ".join(
        sopa.stripped_strings
    )


def carregar_pendentes():
    if not FICHEIRO_PENDENTES.exists():
        return []

    with open(
        FICHEIRO_PENDENTES,
        "r",
        encoding="utf-8"
    ) as ficheiro:

        dados = json.load(ficheiro)

    if isinstance(dados, list):
        return dados

    if isinstance(dados, dict):
        oportunidades = dados.get(
            "oportunidades",
            []
        )

        if isinstance(oportunidades, list):
            return oportunidades

    raise ValueError(
        "Formato invalido em pendentes.json"
    )


# CLASSIFICACAO

def classificar_oportunidade(titulo, texto):
    conteudo = (
        str(titulo) + " " + str(texto)
    ).lower()

    categorias = [
        (
            "Bolsas",
            ["bolsa", "scholarship", "diploma"]
        ),
        (
            "Estágio",
            ["estagio", "estágio", "internship"]
        ),
        (
            "Concursos",
            ["concurso", "competition"]
        ),
        (
            "Formação",
            ["curso", "formação", "training"]
        ),
        (
            "Empreendedorismo",
            ["financiamento", "startup", "credito"]
        )
    ]

    for categoria, palavras in categorias:
        if any(
            palavra in conteudo
            for palavra in palavras
        ):
            return categoria

    return "Emprego"
    # LOCALIZACAO

def identificar_localizacao(texto):
    texto = str(texto).lower()

    if "moçambique" in texto or "mozambique" in texto:
        return "Moçambique"

    if "áfrica do sul" in texto or "south africa" in texto:
        return "África do Sul"

    if "african union" in texto:
        return "África"

    return "A confirmar"


# MESES EM PORTUGUES

MESES = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12
}


def normalizar_mes(texto):
    texto = texto.lower()

    texto = (
        texto.replace("á", "a")
        .replace("ã", "a")
        .replace("â", "a")
        .replace("é", "e")
        .replace("ê", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ô", "o")
        .replace("ú", "u")
        .replace("ç", "c")
    )

    return texto


# EXTRAIR PRAZO

def extrair_prazo(texto):
    texto = str(texto)

    padrao_numerico = (
        r"(?:prazo|deadline|candidaturas até|"
        r"inscrições até|termina em|encerra em)"
        r"\s*:?\s*(\d{1,2}/\d{1,2}/\d{4})"
    )

    resultado = re.search(
        padrao_numerico,
        texto,
        re.IGNORECASE
    )

    if resultado:
        return resultado.group(1)

    padrao_extenso = (
        r"(?:prazo|deadline|candidaturas até|"
        r"inscrições até|termina em|encerra em)"
        r"\s*:?\s*"
        r"(\d{1,2})\s+de\s+"
        r"([A-Za-zÀ-ÿ]+)\s+de\s+"
        r"(\d{4})"
    )

    resultado = re.search(
        padrao_extenso,
        texto,
        re.IGNORECASE
    )

    if resultado:
        dia = int(resultado.group(1))

        mes_nome = normalizar_mes(
            resultado.group(2)
        )

        ano = int(resultado.group(3))

        mes = MESES.get(mes_nome)

        if mes:
            try:
                data = date(
                    ano,
                    mes,
                    dia
                )

                return data.strftime("%d/%m/%Y")

            except ValueError:
                return "Por confirmar"

    return "Por confirmar"


# VERIFICAR PRAZO

def verificar_prazo(prazo):
    try:
        data = datetime.strptime(
            prazo,
            "%d/%m/%Y"
        ).date()

        if data < HOJE:
            return "suspeita_expirada"

        return "aguarda_revisao"

    except (ValueError, TypeError):
        return "prazo_a_confirmar"


# CRIAR OPORTUNIDADE

def criar_oportunidade(titulo, texto, url, fonte):
    prazo = extrair_prazo(texto)

    return {
        "id": gerar_id(url),
        "titulo": titulo,
        "categoria": classificar_oportunidade(
            titulo,
            texto
        ),
        "entidade": "A confirmar",
        "localizacao": identificar_localizacao(texto),
        "abrangencia": "A confirmar",
        "elegibilidade": "A confirmar",
        "prazo": prazo,
        "url_original": url,
        "url_inscricao": "",
        "fonte": fonte,
        "capturado_em": agora(),
        "status": verificar_prazo(prazo),
        "status_aprovacao": "pendente",
        "observacao_revisao": "",
        "texto_fonte": texto[:5000]
    }


# RECOLHER PORTAL DA JUVENTUDE

def recolher_portal():
    oportunidades = []

    print("A consultar Portal da Juventude...")

    pagina = obter_pagina(PORTAL_LISTA)

    sopa = BeautifulSoup(
        pagina.text,
        "html.parser"
    )

    links = set()

    for ancora in sopa.find_all("a", href=True):
        href = ancora["href"]

        if "/oportunidades/" in href:
            links.add(
                urljoin(PORTAL, href)
            )

    print(
        "Oportunidades encontradas:",
        len(links)
    )

    for url in sorted(links):
        try:
            resposta = obter_pagina(url)

            detalhe = BeautifulSoup(
                resposta.text,
                "html.parser"
            )

            titulo_tag = detalhe.find("h1")

            if not titulo_tag:
                titulo_tag = detalhe.find("h2")

            if not titulo_tag:
                continue

            titulo = titulo_tag.get_text(
                " ",
                strip=True
            )

            texto = limpar_texto(detalhe)

            if len(texto) < 40:
                continue

            oportunidade = criar_oportunidade(
                titulo,
                texto,
                url,
                "Portal da Juventude de Moçambique"
            )

            oportunidades.append(oportunidade)

            print("Recolhida:", titulo)

        except Exception as erro:
            print(
                "Oportunidade ignorada:",
                url,
                erro
            )

    return oportunidades
    # RECOLHER TRABALHO REMOTO

def recolher_trabalho_remoto():
    oportunidades = []

    print("A consultar We Work Remotely...")

    resposta = obter_pagina(RSS_REMOTO)

    raiz = ET.fromstring(
        resposta.content
    )

    for item in raiz.findall(".//item"):
        try:
            titulo = item.findtext(
                "title",
                ""
            ).strip()

            url = item.findtext(
                "link",
                ""
            ).strip()

            descricao = item.findtext(
                "description",
                ""
            )

            if not titulo or not url:
                continue

            texto = limpar_texto(descricao)

            oportunidade = criar_oportunidade(
                titulo,
                texto,
                url,
                "We Work Remotely"
            )

            oportunidade["categoria"] = "Emprego"
            oportunidade["tipo"] = "Trabalho remoto"
            oportunidade["abrangencia"] = "Internacional"
            oportunidade["localizacao"] = "Internacional"
            oportunidade["status"] = "prazo_a_confirmar"

            oportunidade["observacao_revisao"] = (
                "Confirmar se aceita candidatos residentes em Moçambique."
            )

            oportunidades.append(oportunidade)

            print("Oferta remota:", titulo)

        except Exception as erro:
            print("Oferta ignorada:", erro)

    return oportunidades


# GUARDAR OPORTUNIDADES

def guardar_oportunidades(novas, erros=None):
    existentes = carregar_pendentes()

    por_id = {}

    for item in existentes:
        if not isinstance(item, dict):
            continue

        identificador = item.get("id")

        if identificador:
            por_id[identificador] = item

    adicionadas = 0

    for item in novas:
        if not isinstance(item, dict):
            continue

        identificador = item.get("id")

        if not identificador:
            continue

        if identificador in por_id:
            continue

        item["status_aprovacao"] = "pendente"

        por_id[identificador] = item
        adicionadas += 1

    lista = list(por_id.values())

    dados = {
        "ultima_atualizacao": agora(),
        "total": len(lista),
        "oportunidades": lista
    }

    if erros:
        dados["erros_recolha"] = erros

    PASTA_DADOS.mkdir(
        parents=True,
        exist_ok=True
    )

    temporario = FICHEIRO_PENDENTES.with_suffix(".tmp")

    with open(
        temporario,
        "w",
        encoding="utf-8"
    ) as ficheiro:

        json.dump(
            dados,
            ficheiro,
            ensure_ascii=False,
            indent=2
        )

    temporario.replace(FICHEIRO_PENDENTES)

    print("Oportunidades novas:", adicionadas)
    print("Total para revisão:", len(lista))


# EXECUTAR RECOLHA

def main():
    print("Livre da Pobreza - Monitor 7.0")
    print("Data:", agora())

    novas = []
    erros = []

    fontes = [
        ("Portal da Juventude", recolher_portal),
        ("We Work Remotely", recolher_trabalho_remoto)
    ]

    for nome, funcao in fontes:
        try:
            print("A consultar:", nome)

            resultado = funcao()

            if resultado:
                novas.extend(resultado)

            print(
                nome,
                "- Encontradas:",
                len(resultado or [])
            )

        except Exception as erro:
            mensagem = f"{nome}: {str(erro)}"

            erros.append(mensagem)

            print("Erro:", mensagem)
            traceback.print_exc()

    if novas:
        guardar_oportunidades(
            novas,
            erros
        )

    elif erros:
        print("As fontes apresentaram erros.")
        print("Os dados existentes foram preservados.")

    else:
        print("Nenhuma oportunidade nova encontrada.")

        guardar_oportunidades(
            [],
            []
        )

    print("Recolha concluída.")


if __name__ == "__main__":
    main()
