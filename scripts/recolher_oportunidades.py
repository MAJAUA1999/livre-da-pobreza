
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
        "(compatible; LivreDaPobrezaBot/3.0)"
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
    "dezembro": 12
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
            return resposta.text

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
        "emprego",
        "assistente",
        "técnico",
        "tecnico"
    ]):
        return "Emprego", "Emprego"

    # Alguns portais apresentam a categoria no texto.
    cabecalho = c[:350].lower()

    if re.search(r"\bemprego\b", cabecalho):
        return "Emprego", "Emprego"

    return "Oportunidade", "Por classificar"


# =========================================================
# 6. LOCALIZAÇÃO E ABRANGÊNCIA
# =========================================================

def identificar_localizacao(texto):
    conteudo = (texto or "").lower()

    # Usar apenas o cabeçalho antes do prazo.
    # Evita confundir países citados no corpo do anúncio.
    cabecalho = re.split(
        r"\bprazo\s*:",
        conteudo,
        maxsplit=1
    )[0]

    if (
        "moçambique" in cabecalho
        or "mozambique" in cabecalho
        or "maputo" in cabecalho
        or "nacional" in cabecalho
    ):
        return "Moçambique"

    if (
        "etiópia" in cabecalho
        or "ethiopia" in cabecalho
    ):
        return "Etiópia"

    if (
        "áfrica do sul" in cabecalho
        or "south africa" in cabecalho
    ):
        return "África do Sul"

    if (
        "africa" in cabecalho
        or "áfrica" in cabecalho
    ):
        return "África"

    if any(p in cabecalho for p in [
        "worldwide",
        "anywhere in the world",
        "global",
        "international"
    ]):
        return "Internacional"

    # Procurar países apenas no cabeçalho.
    for chave, pais in PAISES.items():
        if chave in cabecalho:
            return pais

    # União Africana: elegibilidade regional.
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
        "cidadãos dos estados-membros da união africana"
    ]):
        return (
            "Cidadãos dos Estados-Membros da "
            "União Africana; confirmar os restantes requisitos"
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

def extrair_prazo(texto):
    conteudo = texto or ""

    # Dar prioridade a datas associadas a expressões de prazo.
    padroes_prioritarios = [
        r"(?:prazo|deadline|candidaturas até|inscrições até)"
        r"\s*:?\s*(\d{1,2})\s+de\s+([a-zçã]+)"
        r"\s+de\s+(\d{4})",

        r"(?:prazo|deadline|candidaturas até|inscrições até)"
        r"\s*:?\s*(\d{1,2})/(\d{1,2})/(\d{4})"
    ]

    for padrao in padroes_prioritarios:
        resultado = re.search(
            padrao,
            conteudo,
            re.I
        )

        if resultado:
            grupos = resultado.groups()

            try:
                if len(grupos) == 3 and grupos[1].isdigit():
                    dia, mes, ano = map(int, grupos)
                else:
                    dia = int(grupos[0])
                    mes = MESES.get(grupos[1].lower())
                    ano = int(grupos[2])

                if mes:
                    data = date(ano, mes, dia)
                    return data.strftime("%d/%m/%Y")

            except (ValueError, TypeError):
                pass

    # Se não existir prazo explícito, não escolher
    # uma data aleatória do texto.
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

    conteudo = texto or ""

    # Procurar datas associadas ao encerramento
    # de candidaturas, inscrições ou financiamentos.
    padroes_encerramento = [
        r"(?:termina|terminou|encerra|encerrou|"
        r"terminará|encerrará|prazo final|"
        r"candidaturas até|inscrições até)"
        r"[^.!?\n]{0,120}?"
        r"(\d{1,2})\s+de\s+([a-zçã]+)\s+de\s+(\d{4})",

        r"(?:termina|terminou|encerra|encerrou|"
        r"terminará|encerrará|prazo final)"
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
            try:
                grupos = resultado.groups()

                if indice == 0:
                    dia = int(grupos[0])
                    mes = MESES.get(grupos[1].lower())
                    ano = int(grupos[2])
                else:
                    dia, mes, ano = map(int, grupos)

                if mes:
                    data = date(ano, mes, dia)
                    datas_encerramento.append(data)

            except (ValueError, TypeError):
                continue

    # Uma data de encerramento antiga contradiz
    # um prazo futuro apresentado no cabeçalho.
    for data_encerramento in datas_encerramento:
        if data_encerramento < HOJE:

            if (
                data_principal
                and data_principal != data_encerramento
            ):
                return "suspensa_verificacao"

            return "suspeita_expirada"

    if data_principal is None:
        return "prazo_a_confirmar"

    if data_principal < HOJE:
        return "suspeita_expirada"

    return "aguarda_revisao"
        


# =========================================================
# 9. RESOLVER LINKS DE CANDIDATURA
# =========================================================

def resolver_link(url):
    if not url:
        return ""

    try:
        resposta = sessao.get(
            url,
            timeout=(15, 30),
            allow_redirects=True,
            stream=True
        )

        destino = resposta.url
        resposta.close()

        if destino and destino.startswith("https://"):
            return destino

        if destino and destino.startswith("http://"):
            return destino

    except requests.RequestException as erro:
        print(f"Não foi possível resolver o link: {erro}")

    return url



def extrair_link_inscricao(sopa, url_pagina):
    area = area_principal(sopa)

    palavras_inscricao = [
        "inscreve",
        "inscrição",
        "inscricao",
        "candidatura",
        "candidatar",
        "apply",
        "register",
        "registration",
        "careers",
        "portal oficial",
        "site oficial",
        "candidatar-se",
        "candidate-se"
    ]

    for link in area.find_all("a", href=True):
        texto_link = limpar_texto(
            link.get_text(" ", strip=True)
        ).lower()

        destino = urljoin(
            url_pagina,
            link["href"].strip()
        )

        if not destino.startswith(("http://", "https://")):
            continue

        if destino.rstrip("/") == url_pagina.rstrip("/"):
            continue

        url_baixa = destino.lower()

        corresponde = (
            any(palavra in texto_link for palavra in palavras_inscricao)
            or "lnkd.in/" in url_baixa
            or "careers.au.int" in url_baixa
        )

        if corresponde:
            resolvido = resolver_link(destino)

            if resolvido and resolvido != url_pagina:
                return resolvido

    return ""
    


# =========================================================
# 10. IDENTIFICAR ENTIDADE RESPONSÁVEL
# =========================================================

def identificar_entidade(texto):
    conteudo = (texto or "").lower()

    entidades = [
        ("absa", "Absa Bank Moçambique"),
        ("união africana", "União Africana"),
        ("african union", "União Africana"),
        (
            "african leadership academy",
            "African Leadership Academy"
        ),
        (
            "programa das nações unidas para o desenvolvimento",
            "Programa das Nações Unidas para o Desenvolvimento"
        ),
        (
            "united nations development programme",
            "Programa das Nações Unidas para o Desenvolvimento"
        ),
        ("pnud", "Programa das Nações Unidas para o Desenvolvimento"),
        ("bci", "BCI"),
        ("friedrich-ebert", "Fundação Friedrich Ebert"),
        ("friedrich ebert", "Fundação Friedrich Ebert")
    ]

    for palavra, nome in entidades:
        if palavra in conteudo:
            return nome

    return "Por confirmar"


# =========================================================
# 11. RECOLHER OPORTUNIDADES DO PORTAL DA JUVENTUDE
# =========================================================

def recolher_portal():
    oportunidades = []
    erros = []

    print("A consultar Portal da Juventude...")

    try:
        html = obter_pagina(PORTAL_LISTA)
        sopa = BeautifulSoup(html, "html.parser")

        urls = []

        for link in sopa.find_all("a", href=True):
            endereco = urljoin(
                PORTAL_LISTA,
                link["href"]
            )

            caminho = urlparse(endereco).path

            if "/oportunidades/" in caminho:
                if endereco not in urls:
                    urls.append(endereco)

        print(
            "Páginas de oportunidades encontradas:",
            len(urls)
        )

        for numero, url in enumerate(urls[:150], start=1):
            try:
                print(
                    f"A analisar oportunidade {numero}/{min(len(urls), 150)}"
                )

                pagina = obter_pagina(url)

                detalhe = BeautifulSoup(
                    pagina,
                    "html.parser"
                )

                principal = area_principal(detalhe)

                titulo_tag = (
                    principal.find("h1")
                    or principal.find("h2")
                    or detalhe.find("title")
                )

                titulo = (
                    titulo_tag.get_text(" ", strip=True)
                    if titulo_tag
                    else "Oportunidade sem título"
                )

                texto = limpar_texto(
                    str(principal)
                )

                if len(texto) < 40:
                    print("Página ignorada: conteúdo insuficiente.")
                    continue

                               categoria, tipo = classificar_oportunidade(
                    titulo,
                    texto
                )

                localizacao = identificar_localizacao(texto)

                abrangencia = identificar_abrangencia(
                    localizacao,
                    texto
                )

                elegibilidade = identificar_elegibilidade(
                    texto
                )

                prazo = extrair_prazo(texto)

                estado_prazo = verificar_prazo(prazo, texto)

                link_inscricao = extrair_link_inscricao(
                    detalhe,
                    url
                )

                # Excepção conhecida do ReadyToWork.
                if (
                    "readytowork" in titulo.lower()
                    or "ready to work" in titulo.lower()
                ): 
                    categoria = "Formação"
                    tipo = "Formação profissional"

                    if (
                        not link_inscricao
                        and "lnkd.in/eMpEnrdq" in pagina
                    ):
                        link_inscricao = (
                            "https://readytowork-absa.flowmz.com/pt"
                            "?cmpid=SMPA_gJAtO7"
                        )

                entidade = identificar_entidade(texto)

                # Nunca aprovar automaticamente.
                oportunidade = {
                    "id": gerar_id(url),
                    "titulo": titulo,
                    "categoria": categoria,
                    "tipo_oportunidade": tipo,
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
                    "observacao_revisao": (
                        "Recolhida automaticamente. "
                        "Confirmar entidade, localização, "
                        "elegibilidade, prazo e link de candidatura "
                        "antes de aprovar."
                    ),
                    "texto_fonte": texto[:6000]
                }

                oportunidades.append(oportunidade)

            except Exception as erro:
                mensagem = f"{url}: {erro}"
                erros.append(mensagem)
                print("ERRO:", mensagem)

    except Exception as erro:
        mensagem = f"Portal da Juventude: {erro}"
        erros.append(mensagem)
        print("ERRO:", mensagem)

    print(
        "Oportunidades recolhidas no Portal:",
        len(oportunidades)
    )

    return oportunidades, erros


# =========================================================
# 12. RECOLHER TRABALHO REMOTO
# =========================================================

def recolher_trabalho_remoto():
    oportunidades = []
    erros = []

    print("A consultar We Work Remotely...")

    try:
        xml = obter_pagina(RSS_REMOTO)

        raiz = ET.fromstring(xml)

        itens = raiz.findall(".//item")

        print(
            "Anúncios remotos encontrados:",
            len(itens)
        )

        for item in itens[:60]:
            try:
                titulo = item.findtext(
                    "title",
                    default="Emprego remoto"
                ).strip()

                url = item.findtext(
                    "link",
                    default=""
                ).strip()

                descricao_html = item.findtext(
                    "description",
                    default=""
                )

                if not url:
                    continue

                sopa = BeautifulSoup(
                    descricao_html,
                    "html.parser"
                )

                descricao = limpar_texto(
                    descricao_html
                )

                link_inscricao = ""

                for link in sopa.find_all("a", href=True):
                    endereco = urljoin(
                        url,
                        link["href"]
                    )

                    texto_link = link.get_text(
                        " ",
                        strip=True
                    ).lower()

                    if any(p in texto_link for p in [
                        "apply",
                        "application",
                        "careers",
                        "apply now"
                    ]):
                        link_inscricao = endereco
                        break

                # Procurar links de candidatura na descrição.
                if not link_inscricao:
                    encontrados = re.findall(
                        r'https?://[^\s"<>]+',
                        descricao_html
                    )

                    for endereco in encontrados:
                        endereco = endereco.rstrip(".,)")

                        if any(p in endereco.lower() for p in [
                            "career",
                            "apply",
                            "application"
                        ]):
                            link_inscricao = endereco
                            break

                oportunidade = {
                    "id": gerar_id(url),
                    "titulo": titulo,
                    "categoria": "Emprego",
                    "tipo_oportunidade": "Trabalho remoto",
                    "entidade": titulo.split(":")[0][:100],
                    "localizacao": "Internacional — remoto",
                    "abrangencia": "Internacional",
                    "elegibilidade": (
                        "A confirmar para candidatos de Moçambique. "
                        "Verificar os países aceites pelo empregador."
                    ),
                    "prazo": "Por confirmar",
                    "url_original": url,
                    "url_inscricao": link_inscricao,
                    "fonte": "We Work Remotely",
                    "capturado_em": agora(),
                    "status": "prazo_a_confirmar",
                    "status_aprovacao": "pendente",
                    "observacao_revisao": (
                        "Anúncio remoto recolhido automaticamente. "
                        "Confirmar legitimidade do empregador, "
                        "países elegíveis, prazo e candidatura."
                    ),
                    "texto_fonte": descricao[:6000]
                }

                oportunidades.append(oportunidade)

            except Exception as erro:
                mensagem = f"Anúncio remoto: {erro}"
                erros.append(mensagem)
                print("ERRO:", mensagem)

    except Exception as erro:
        mensagem = f"We Work Remotely: {erro}"
        erros.append(mensagem)
        print("ERRO:", mensagem)

    print(
        "Empregos remotos recolhidos:",
        len(oportunidades)
    )

    return oportunidades, erros

# =========================================================
# 13. GUARDAR OPORTUNIDADES SEM PERDER DADOS
# =========================================================

def guardar_oportunidades(novas, erros):
    dados = carregar_pendentes()

    antigas = dados.get("oportunidades", [])

    por_url = {}

    for item in antigas:
        if not isinstance(item, dict):
            continue

        url = item.get("url_original", "").strip()

        if url:
            por_url[url] = item

    adicionadas = 0
    atualizadas = 0

    for item in novas:
        url = item.get("url_original", "").strip()

        if not url:
            continue

        antiga = por_url.get(url)

        if antiga:
            combinado = {
                **antiga,
                **item
            }

            # Preservar sempre a aprovação humana.
            combinado["status_aprovacao"] = antiga.get(
                "status_aprovacao",
                "pendente"
            )

            # Preservar o estado decidido manualmente.
            combinado["status"] = antiga.get(
                "status",
                item.get("status", "prazo_a_confirmar")
            )

            # Preservar observações da revisão humana.
            combinado["observacao_revisao"] = antiga.get(
                "observacao_revisao",
                item.get("observacao_revisao", "")
            )

            # Preservar link de inscrição confirmado manualmente.
            if antiga.get("url_inscricao"):
                combinado["url_inscricao"] = antiga["url_inscricao"]

            por_url[url] = combinado
            atualizadas += 1

        else:
            por_url[url] = item
            adicionadas += 1

    dados["ultima_atualizacao"] = agora()
    dados["oportunidades"] = list(por_url.values())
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

    # Substituição segura do ficheiro.
    temporario.replace(FICHEIRO_PENDENTES)

    print("\n========== RESULTADO ==========")
    print("Novas oportunidades:", adicionadas)
    print("Oportunidades actualizadas:", atualizadas)
    print("Total guardado:", len(dados["oportunidades"]))
    print("Erros encontrados:", len(erros))

    for erro in erros:
        print("ERRO:", erro)

    print("================================")


# =========================================================
# 14. EXECUÇÃO PRINCIPAL
# =========================================================

def main():
    print("\n================================")
    print("LIVRE DA POBREZA")
    print("MONITORIZAÇÃO DE OPORTUNIDADES")
    print("================================\n")

    print("Data da pesquisa:", agora())

    portal, erros_portal = recolher_portal()

    remoto, erros_remoto = recolher_trabalho_remoto()

    novas = portal + remoto

    erros = erros_portal + erros_remoto

    # Não substituir os dados anteriores se todas
    # as fontes falharem.
    if not novas and len(erros) >= 2:
        raise RuntimeError(
            "Todas as fontes falharam. "
            "Os dados anteriores foram preservados."
        )

    guardar_oportunidades(
        novas,
        erros
    )

    print("\nPesquisa concluída.")
    print("As oportunidades continuam pendentes de revisão.")
    print("Nenhuma oportunidade foi publicada automaticamente.")


# =========================================================
# 15. INICIAR PROGRAMA
# =========================================================

if __name__ == "__main__":
    main()
    
    
