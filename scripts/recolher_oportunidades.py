
import json
import hashlib
import re
import time
import xml.etree.ElementTree as ET

from datetime import datetime, timezone, date
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup


# =========================================================
# 1. CONFIGURAÇÕES GERAIS
# =========================================================

BASE = Path(__file__).resolve().parent.parent
PASTA_DADOS = BASE / "dados"
FICHEIRO_PENDENTES = PASTA_DADOS / "pendentes.json"

PORTAL = "https://www.juventude.mjd.gov.mz"
PORTAL_LISTA = f"{PORTAL}/oportunidades"

RSS_REMOTO = "https://weworkremotely.com/remote-jobs.rss"

HOJE = date.today()

CABECALHOS = {
    "User-Agent": (
        "Mozilla/5.0 "
        "(compatible; LivreDaPobrezaBot/4.0)"
    )
}


# =========================================================
# 2. SESSÃO HTTP COM NOVAS TENTATIVAS
# =========================================================

sessao = requests.Session()
sessao.headers.update(CABECALHOS)

repetir = Retry(
    total=3,
    connect=3,
    read=3,
    backoff_factor=2,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"]
)

adaptador = HTTPAdapter(max_retries=repetir)

sessao.mount("https://", adaptador)
sessao.mount("http://", adaptador)


# =========================================================
# 3. MESES E PAÍSES
# =========================================================

MESES = {
    "janeiro": 1,
    "fevereiro": 2,
    "março": 3,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12
}

PAISES = {
    "moçambique": "Moçambique",
    "mozambique": "Moçambique",
    "ethiopia": "Etiópia",
    "etiópia": "Etiópia",
    "south africa": "África do Sul",
    "áfrica do sul": "África do Sul",
    "kenya": "Quénia",
    "quénia": "Quénia",
    "nigeria": "Nigéria",
    "nigéria": "Nigéria",
    "angola": "Angola",
    "zambia": "Zâmbia",
    "zâmbia": "Zâmbia",
    "zimbabwe": "Zimbabwe",
    "botswana": "Botswana",
    "tanzania": "Tanzânia",
    "tanzânia": "Tanzânia",
    "ghana": "Gana",
    "rwanda": "Ruanda",
    "uganda": "Uganda",
    "senegal": "Senegal",
    "cameroon": "Camarões",
    "camarões": "Camarões",
    "united states": "Estados Unidos",
    "usa": "Estados Unidos",
    "united kingdom": "Reino Unido",
    "uk": "Reino Unido",
    "canada": "Canadá",
    "canadá": "Canadá",
    "australia": "Austrália",
    "austrália": "Austrália",
    "france": "França",
    "frança": "França",
    "germany": "Alemanha",
    "alemanha": "Alemanha",
    "portugal": "Portugal",
    "brazil": "Brasil",
    "brasil": "Brasil",
    "india": "Índia",
    "índia": "Índia"
}


# =========================================================
# 4. FUNÇÕES BÁSICAS
# =========================================================

def agora():
    return datetime.now(timezone.utc).isoformat()

def obter_pagina(url, timeout=60):
    ultimo_erro = None

    for tentativa in range(3):
        try:
            resposta = sessao.get(
                url,
                timeout=(20, timeout)
            )

            resposta.raise_for_status()

            return resposta

        except requests.RequestException as erro:
            ultimo_erro = erro

            print(
                f"Tentativa {tentativa + 1}/3 falhou: {url}"
            )

            if tentativa < 2:
                time.sleep(5 * (tentativa + 1))

    raise ultimo_erro

def limpar_texto(html):
    sopa = BeautifulSoup(
        html or "",
        "html.parser"
    )

    for elemento in sopa([
        "script",
        "style",
        "noscript",
        "footer",
        "nav"
    ]):
        elemento.decompose()

    return " ".join(sopa.stripped_strings)


def area_principal(sopa):
    return (
        sopa.find("main")
        or sopa.find("article")
        or sopa.find(attrs={"role": "main"})
        or sopa.body
        or sopa
    )


def gerar_id(url):
    return hashlib.sha256(
        url.encode("utf-8")
    ).hexdigest()[:12]


def carregar_pendentes():
    if not FICHEIRO_PENDENTES.exists():
        return {
            "ultima_atualizacao": None,
            "oportunidades": []
        }

    with open(
        FICHEIRO_PENDENTES,
        "r",
        encoding="utf-8"
    ) as ficheiro:
        dados = json.load(ficheiro)

    if isinstance(dados, list):
        return {
            "ultima_atualizacao": None,
            "oportunidades": dados
        }

    if not isinstance(dados, dict):
        raise ValueError(
            "Formato inválido em dados/pendentes.json"
        )

    if not isinstance(
        dados.get("oportunidades"),
        list
    ):
        dados["oportunidades"] = []

    return dados


# =========================================================
# 5. CLASSIFICAÇÃO DAS OPORTUNIDADES
# =========================================================

def classificar_oportunidade(titulo, texto):
    t = (titulo or "").lower()
    c = (texto or "").lower()[:2500]

    # Formação
    if any(p in t for p in [
        "readytowork",
        "ready to work",
        "curso",
        "formação",
        "formacao",
        "training",
        "capacitação",
        "capacitation"
    ]):
        return "Formação", "Formação profissional"

    # Bolsas
    if any(p in t for p in [
        "bolsa",
        "scholarship",
        "fellowship",
        "diploma",
        "bursary"
    ]):
        return "Bolsas", "Bolsa de estudo"

    if any(p in c for p in [
        "bolsa de estudo",
        "scholarship",
        "financial aid",
        "apoio financeiro"
    ]):
        return "Bolsas", "Bolsa de estudo"

    # Estágios
    if any(p in t for p in [
        "estágio",
        "estagio",
        "internship",
        "trainee"
    ]):
        return "Estágio", "Estágio"

    # Concursos
    if any(p in t for p in [
        "concurso",
        "competição",
        "competicao",
        "competition",
        "challenge",
        "prémio",
        "premio"
    ]):
        return "Concursos", "Concurso"

    # Empreendedorismo e financiamento
    if any(p in t for p in [
        "financiamento",
        "crédito",
        "credito",
        "startup",
        "empreendedorismo",
        "grant",
        "funding"
    ]):
        return (
            "Empreendedorismo",
            "Empreendedorismo e financiamento"
        )

    # Emprego
    if any(p in t for p in [
        "emprego",
        "vaga",
        "job",
        "remote",
        "remoto",
        "assistant",
        "manager",
        "developer",
        "specialist",
        "director",
        "marketing",
        "sales",
        "counsel",
        "assistente",
        "técnico",
        "tecnico"
    ]):
        return "Emprego", "Emprego"

    cabecalho = c[:350]

    if re.search(r"\bemprego\b", cabecalho):
        return "Emprego", "Emprego"

    return "Oportunidade", "Por classificar"


# =========================================================
# 6. LOCALIZAÇÃO E ABRANGÊNCIA
# =========================================================

def identificar_localizacao(texto):
    conteudo = (texto or "").lower()

    cabecalho = re.split(
        r"\bprazo\s*:",
        conteudo,
        maxsplit=1
    )[0]

    if any(p in cabecalho for p in [
        "moçambique",
        "mozambique",
        "maputo",
        "nacional"
    ]):
        return "Moçambique"

    if any(p in cabecalho for p in [
        "etiópia",
        "ethiopia"
    ]):
        return "Etiópia"

    if any(p in cabecalho for p in [
        "áfrica do sul",
        "south africa"
    ]):
        return "África do Sul"

    if any(p in cabecalho for p in [
        "worldwide",
        "anywhere in the world",
        "global",
        "international"
    ]):
        return "Internacional"

    if "africa" in cabecalho or "áfrica" in cabecalho:
        return "África"

    for chave, pais in PAISES.items():
        if chave in cabecalho:
            return pais

    if any(p in conteudo for p in [
        "african union member states",
        "estados-membros da união africana",
        "união africana",
        "african union"
    ]):
        return "África"

    return "Por confirmar"


def identificar_abrangencia(localizacao, texto):
    conteudo = (texto or "").lower()

    if localizacao == "Moçambique":
        return "Nacional"

    if localizacao in [
        "África",
        "Etiópia",
        "África do Sul",
        "Quénia",
        "Nigéria",
        "Angola",
        "Zâmbia",
        "Zimbabwe",
        "Botswana",
        "Tanzânia",
        "Gana",
        "Ruanda",
        "Uganda",
        "Senegal",
        "Camarões"
    ]:
        return "Africana"

    if localizacao == "Internacional":
        return "Internacional"

    if any(p in conteudo for p in [
        "worldwide",
        "anywhere in the world",
        "global applicants",
        "all countries",
        "open internationally"
    ]):
        return "Internacional"

    return "A confirmar"


# =========================================================
# 7. ELEGIBILIDADE
# =========================================================

def identificar_elegibilidade(texto):
    conteudo = (texto or "").lower()

    if any(p in conteudo for p in [
        "citizens of any country",
        "all nationalities",
        "open to all nationalities",
        "qualquer nacionalidade",
        "todos os países"
    ]):
        return (
            "Aberta a várias nacionalidades; "
            "confirmar condições"
        )

    if any(p in conteudo for p in [
        "citizens of african union member states",
        "citizens of member states of the african union",
        "nationals of au member states",
        "african union member countries",
        "cidadãos dos estados-membros da união africana"
    ]):
        return (
            "O critério de nacionalidade inclui cidadãos "
            "dos Estados-Membros da União Africana. "
            "Candidatos moçambicanos poderão cumprir este "
            "critério, sujeitos aos restantes requisitos."
        )

    if (
        "moçambique" in conteudo
        or "mozambique" in conteudo
    ):
        return (
            "Moçambique mencionado na fonte; "
            "confirmar requisitos"
        )

    return "A confirmar para candidatos de Moçambique"


# =========================================================
# 8. EXTRAÇÃO E VERIFICAÇÃO DE PRAZOS
# =========================================================
def converter_data(dia, mes, ano):
    try:
        if isinstance(mes, str):
            if mes.isdigit():
                mes = int(mes)
            else:
                mes = MESES.get(mes.lower())

        if not mes:
            return None

        return date(
            int(ano),
            int(mes),
            int(dia)
        )

    except (ValueError, TypeError):
        return None

def extrair_prazo(texto):
    conteudo = texto or ""

    padroes_prioritarios = [
        r"(?:prazo|deadline|candidaturas até|inscrições até)"
        r"\s*:?\s*(\d{1,2})\s+de\s+([a-zçã]+)"
        r"\s+de\s+(\d{4})",

        r"(?:prazo|deadline|candidaturas até|inscrições até)"
        r"\s*:?\s*(\d{1,2})/(\d{1,2})/(\d{4})"
    ]

    for indice, padrao in enumerate(padroes_prioritarios):
        resultado = re.search(
            padrao,
            conteudo,
            re.I
        )

        if not resultado:
            continue

        grupos = resultado.groups()

        if indice == 0:
            data_encontrada = converter_data(
                grupos[0],
                grupos[1],
                grupos[2]
            )
        else:
            data_encontrada = converter_data(
                grupos[0],
                grupos[1],
                grupos[2]
            )

        if data_encontrada:
            return data_encontrada.strftime("%d/%m/%Y")

    return "Por confirmar"


def verificar_prazo(prazo, texto=""):
    data_principal = None

    if prazo != "Por confirmar":
        try:
            data_principal = datetime.strptime(
                prazo,
                "%d/%m/%Y"
            ).date()
        except ValueError:
            data_principal = None

    conteudo = (texto or "").lower()

    padroes_encerramento = [
        r"(?:termina|terminou|encerra|encerrou|"
        r"terminará|encerrará|ended|closed|"
        r"applications close|deadline was)"
        r"[^.!?\n]{0,120}?"
        r"(\d{1,2})\s+de\s+([a-zçã]+)\s+de\s+(\d{4})",

        r"(?:termina|terminou|encerra|encerrou|"
        r"terminará|encerrará|ended|closed|"
        r"applications close|deadline was)"
        r"[^.!?\n]{0,120}?"
        r"(\d{1,2})/(\d{1,2})/(\d{4})"
    ]

    datas_encerramento = []

    for indice, padrao in enumerate(padroes_encerramento):
        for resultado in re.finditer(
            padrao,
            conteudo,
            re.I
        ):
            grupos = resultado.groups()

            if indice == 0:
                data_encontrada = converter_data(
                    grupos[0],
                    grupos[1],
                    grupos[2]
                )
            else:
                data_encontrada = converter_data(
                    grupos[0],
                    grupos[1],
                    grupos[2]
                )

            if data_encontrada:
                datas_encerramento.append(data_encontrada)

    # Detectar anúncios que indicam candidaturas contínuas.
    candidaturas_continuas = any(p in conteudo for p in [
        "applications accepted continuously",
        "applications are accepted continuously",
        "rolling applications",
        "rolling basis",
        "open year-round",
        "candidaturas contínuas",
        "inscrições contínuas"
    ])

    if candidaturas_continuas and data_principal:
        return "suspensa_verificacao"

    for data_encerramento in datas_encerramento:
        if (
            data_principal
            and data_principal != data_encerramento
        ):
            return "suspensa_verificacao"

        if data_encerramento < HOJE:
            return "suspeita_expirada"

    if data_principal is None:
        return "prazo_a_confirmar"

    if data_principal < HOJE:
        return "suspeita_expirada"

    return "aguarda_revisao"
def verificar_prazo(prazo, texto=""):
    if prazo == "Por confirmar":
        return "prazo_a_confirmar"

    try:
        data_prazo = datetime.strptime(
            prazo,
            "%d/%m/%Y"
        ).date()

        if data_prazo < HOJE:
            return "suspeita_expirada"

        texto_normalizado = texto.lower()

        indicacoes_encerramento = [
            "candidaturas encerradas",
            "inscrições encerradas",
            "processo encerrado",
            "não são aceites candidaturas",
            "nao sao aceites candidaturas",
            "applications are closed",
            "application closed",
            "no longer accepting applications"
        ]

        if any(
            indicacao in texto_normalizado
            for indicacao in indicacoes_encerramento
        ):
            return "suspensa_verificacao"

        return "aguarda_revisao"

    except (ValueError, TypeError):
        return "prazo_a_confirmar"


def resolver_link(url):
    try:
        resposta = SESSAO.get(
            url,
            headers=CABECALHOS,
            timeout=(20, 40),
            allow_redirects=True
        )

        if resposta.status_code >= 400:
            return url

        return resposta.url

    except requests.RequestException:
        return url


def extrair_link_inscricao(sopa, url_pagina):
    palavras_chave = [
        "inscrever",
        "inscrição",
        "candidatar",
        "candidatura",
        "apply",
        "application",
        "register",
        "registration",
        "careers",
        "portal oficial",
        "site oficial"
    ]

    links = []

    for ancora in sopa.find_all("a", href=True):
        texto_link = (
            ancora.get_text(" ", strip=True)
            .lower()
        )

        href = ancora.get("href", "").strip()

        if not href:
            continue

        if href.startswith("#"):
            continue

        if href.lower().startswith("javascript:"):
            continue

        link_completo = urljoin(
            url_pagina,
            href
        )

        if not link_completo.startswith(("http://", "https://")):
            continue

        if any(
            palavra in texto_link
            for palavra in palavras_chave
        ):
            links.append(link_completo)

    for link in links:
        link_final = resolver_link(link)

        if link_final:
            return link_final

    return ""


def identificar_entidade(texto):
    texto = texto.lower()

    entidades = [
        ("absa", "Absa Bank Moçambique"),
        ("african union", "União Africana"),
        ("união africana", "União Africana"),
        ("uniao africana", "União Africana"),
        ("african leadership academy", "African Leadership Academy"),
        ("undp", "Programa das Nações Unidas para o Desenvolvimento"),
        ("pnud", "Programa das Nações Unidas para o Desenvolvimento"),
        ("bci", "Banco Comercial e de Investimentos"),
        ("friedrich ebert", "Fundação Friedrich Ebert"),
        ("we work remotely", "We Work Remotely")
    ]

    for palavra, entidade in entidades:
        if palavra in texto:
            return entidade

    return "Entidade não identificada"


def recolher_portal():
    oportunidades = []

    print("A consultar Portal da Juventude...")

    try:
        pagina = obter_pagina(PORTAL_LISTA)

        sopa = BeautifulSoup(
            pagina.text,
            "html.parser"
        )

        links = []

        for ancora in sopa.find_all("a", href=True):
            href = ancora.get("href", "").strip()

            if "/oportunidades/" in href:
                link = urljoin(PORTAL, href)

                if link not in links:
                    links.append(link)

        print(
            f"Oportunidades encontradas no portal: {len(links)}"
        )

        for url in links:
            try:
                pagina_detalhe = obter_pagina(url)

                detalhe = BeautifulSoup(
                    pagina_detalhe.text,
                    "html.parser"
                )

                titulo_tag = detalhe.find("h1")

                if not titulo_tag:
                    titulo_tag = detalhe.find("h2")

                if not titulo_tag:
                    print("Título não encontrado:", url)
                    continue

                titulo = titulo_tag.get_text(
                    " ",
                    strip=True
                )

                texto = limpar_texto(
                    area_principal(detalhe)
                )

                if len(texto) < 40:
                    print("Conteúdo insuficiente:", url)
                    continue

                categoria, tipo = classificar_oportunidade(
                    titulo,
                    texto
                )

                localizacao = identificar_localizacao(
                    texto
                )

                abrangencia = identificar_abrangencia(
                    localizacao,
                    texto
                )

                elegibilidade = identificar_elegibilidade(
                    texto
                )

                prazo = extrair_prazo(texto)

                estado_prazo = verificar_prazo(
                    prazo,
                    texto
                )

                entidade = identificar_entidade(
                    titulo + " " + texto
                )

                link_inscricao = extrair_link_inscricao(
                    detalhe,
                    url
                )

                if (
                    "readytowork" in titulo.lower()
                    or "ready to work" in titulo.lower()
                ):
                    entidade = "Absa Bank Moçambique"

                oportunidade = {
                    "id": gerar_id(url),
                    "titulo": titulo,
                    "categoria": categoria,
                    "tipo": tipo,
                    "entidade": entidade,
                    "localizacao": localizacao,
                    "abrangencia": abrangencia,
                    "elegibilidade": elegibilidade,
                    "prazo": prazo,
                    "url_original": url,
                    "url_inscricao": link_inscricao,
                    "fonte": "Portal da Juventude de Moçambique",
                    "capturado_em": agora(),
                    "status": estado_prazo,
                    "status_aprovacao": "pendente",
                    "observacao_revisao": "",
                    "texto_fonte": texto[:5000]
                }

                oportunidades.append(oportunidade)

                print("Recolhida:", titulo)

                time.sleep(1)

                        except Exception as erro:
                import traceback

                print(
                    "Erro ao consultar oportunidade:",
                    url,
                    erro
                )

                traceback.print_exc()
                break

        return oportunidades

    except Exception as erro:
        print("Erro no Portal da Juventude:", erro)
        raise


def recolher_trabalho_remoto():
    oportunidades = []

    print("A consultar ofertas de trabalho remoto...")

    try:
        resposta = obter_pagina(RSS_REMOTO)

        raiz = ET.fromstring(resposta.content)

        for item in raiz.findall(".//item"):
            titulo = item.findtext("title", default="").strip()

            link = item.findtext("link", default="").strip()

            descricao_html = item.findtext(
                "description",
                default=""
            )

            if not titulo or not link:
                continue

            descricao = limpar_texto(
                descricao_html
            )

            texto_completo = titulo + " " + descricao

            categoria, tipo = classificar_oportunidade(
                titulo,
                texto_completo
            )

            if categoria != "Emprego":
                categoria = "Emprego"

            link_inscricao = ""

            sopa_descricao = BeautifulSoup(
                descricao_html,
                "html.parser"
            )

            for ancora in sopa_descricao.find_all(
                "a",
                href=True
            ):
                href = ancora.get("href", "").strip()

                if href.startswith(("http://", "https://")):
                    link_inscricao = href
                    break

            oportunidade = {
                "id": gerar_id(link),
                "titulo": titulo,
                "categoria": categoria,
                "tipo": "Trabalho remoto",
                "entidade": "We Work Remotely",
                "localizacao": "Internacional",
                "abrangencia": "Internacional",
                "elegibilidade": "A confirmar",
                "prazo": "Por confirmar",
                "url_original": link,
                "url_inscricao": link_inscricao or link,
                "fonte": "We Work Remotely",
                "capturado_em": agora(),
                "status": "prazo_a_confirmar",
                "status_aprovacao": "pendente",
                "observacao_revisao": (
                    "Confirmar se aceita candidaturas "
                    "de residentes em Moçambique."
                ),
                "texto_fonte": descricao[:5000]
            }

            oportunidades.append(oportunidade)

            print("Oferta remota recolhida:", titulo)

        return oportunidades

    except Exception as erro:
        print("Erro no RSS de trabalho remoto:", erro)
        raise
def guardar_oportunidades(novas, erros=None):
    existentes = carregar_pendentes()

    if erros is None:
        erros = []

    mapa = {}

    for oportunidade in existentes:
        identificador = oportunidade.get("id")

        if identificador:
            mapa[identificador] = oportunidade

    adicionadas = 0
    atualizadas = 0

    for nova in novas:
        identificador = nova.get("id")

        if not identificador:
            continue

        if identificador in mapa:
            antiga = mapa[identificador]

            nova["status_aprovacao"] = antiga.get(
                "status_aprovacao",
                "pendente"
            )

            nova["status"] = antiga.get(
                "status",
                nova.get("status", "aguarda_revisao")
            )

            nova["observacao_revisao"] = antiga.get(
                "observacao_revisao",
                ""
            )

            if antiga.get("url_inscricao_confirmada"):
                nova["url_inscricao"] = antiga[
                    "url_inscricao_confirmada"
                ]

            if antiga.get("elegibilidade_confirmada"):
                nova["elegibilidade"] = antiga[
                    "elegibilidade_confirmada"
                ]

            mapa[identificador] = {
                **antiga,
                **nova
            }

            atualizadas += 1

        else:
            mapa[identificador] = nova
            adicionadas += 1

    resultado = {
        "ultima_atualizacao": agora(),
        "total": len(mapa),
        "oportunidades": list(mapa.values())
    }

    PASTA_DADOS.mkdir(
        parents=True,
        exist_ok=True
    )

    temporario = FICHEIRO_PENDENTES.with_suffix(
        ".tmp"
    )

    with open(
        temporario,
        "w",
        encoding="utf-8"
    ) as ficheiro:
        json.dump(
            resultado,
            ficheiro,
            ensure_ascii=False,
            indent=2
        )

    temporario.replace(FICHEIRO_PENDENTES)

    print("")
    print("===== RESULTADO DA RECOLHA =====")
    print("Novas oportunidades:", adicionadas)
    print("Oportunidades atualizadas:", atualizadas)
    print("Total de oportunidades:", len(mapa))
    print("Erros encontrados:", len(erros))
    print("Ficheiro:", FICHEIRO_PENDENTES)
    print("")
    print(
        "ATENÇÃO: todas as oportunidades continuam "
        "dependentes de aprovação manual."
    )


def main():
    print("")
    print("======================================")
    print(" LIVRE DA POBREZA - RECOLHA AUTOMÁTICA")
    print("======================================")
    print("Data:", agora())
    print("")

    todas = []
    erros = []

    fontes = [
        ("Portal da Juventude", recolher_portal),
        ("We Work Remotely", recolher_trabalho_remoto)
    ]

    for nome, funcao in fontes:
        try:
            resultados = funcao()

            if resultados:
                todas.extend(resultados)

            print(
                nome,
                "- oportunidades recolhidas:",
                len(resultados)
            )

        except Exception as erro:
            mensagem = f"{nome}: {str(erro)}"

            erros.append(mensagem)

            print("ERRO:", mensagem)

    if not todas and len(erros) == len(fontes):
        raise RuntimeError(
            "Todas as fontes falharam. "
            "O ficheiro de oportunidades pendentes "
            "não será alterado."
        )

    guardar_oportunidades(
        todas,
        erros
    )

    print("")
    print("Recolha concluída.")
    print(
        "Nenhuma oportunidade foi publicada automaticamente."
    )


if __name__ == "__main__":
    main()
