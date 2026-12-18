import json
import hashlib
import re
from datetime import datetime, timezone, date
from pathlib import Path
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup


BASE = Path(__file__).resolve().parent.parent
PASTA_DADOS = BASE / "dados"
FICHEIRO_PENDENTES = PASTA_DADOS / "pendentes.json"

PORTAL = "https://www.juventude.mjd.gov.mz"
PORTAL_LISTA = PORTAL + "/oportunidades"
RSS_REMOTO = "https://weworkremotely.com/remote-jobs.rss"

HOJE = date.today()

CABECALHOS = {
    "User-Agent": "Mozilla/5.0 (compatible; LivreDaPobrezaBot/2.0)"
}

sessao = requests.Session()
sessao.headers.update(CABECALHOS)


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
    sopa = BeautifulSoup(html or "", "html.parser")

    for elemento in sopa([
        "script", "style", "noscript", "footer", "nav"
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

    with open(FICHEIRO_PENDENTES, "r", encoding="utf-8") as f:
        dados = json.load(f)

    if isinstance(dados, list):
        return {
            "ultima_atualizacao": None,
            "oportunidades": dados
        }

    if not isinstance(dados, dict):
        raise ValueError("Formato inválido em pendentes.json")

    dados.setdefault("oportunidades", [])
    return dados


def classificar_oportunidade(titulo, texto):
    t = (titulo or "").lower()
    c = (texto or "").lower()[:3500]

    # Formação
    if any(p in t for p in [
        "readytowork", "ready to work", "curso",
        "formação", "formacao", "training",
        "capacitação", "capacitation"
    ]):
        return "Formação", "Formação profissional"

    # Bolsas
    if any(p in t for p in [
        "bolsa", "scholarship", "fellowship",
        "diploma", "bursary"
    ]):
        return "Bolsas", "Bolsa de estudo"

    if any(p in c for p in [
        "bolsa de estudo", "scholarship",
        "financial aid", "apoio financeiro"
    ]):
        return "Bolsas", "Bolsa de estudo"

    # Estágios
    if any(p in t for p in [
        "estágio", "estagio", "internship",
        "trainee"
    ]):
        return "Estágio", "Estágio"

    # Concursos
    if any(p in t for p in [
        "concurso", "competição", "competicao",
        "competition", "challenge", "prémio", "premio"
    ]):
        return "Concursos", "Concurso"

    # Empreendedorismo e financiamento
    if any(p in t for p in [
        "financiamento", "crédito", "credito",
        "startup", "empreendedorismo",
        "grant", "funding"
    ]):
        return "Empreendedorismo", "Empreendedorismo e financiamento"

    # Emprego
    if any(p in t for p in [
        "emprego", "vaga", "job", "remote",
        "remoto", "assistant", "manager",
        "developer", "specialist", "director",
        "marketing", "sales", "counsel"
    ]):
        return "Emprego", "Emprego"

    return "Oportunidade", "Por classificar"


def identificar_localizacao(texto):
    conteudo = (texto or "").lower()

    for chave, pais in PAISES.items():
        if chave in conteudo:
            return pais

    if any(p in conteudo for p in [
        "african union", "união africana",
        "african countries", "estados-membros da união africana"
    ]):
        return "África"

    if any(p in conteudo for p in [
        "worldwide", "anywhere in the world",
        "global", "worldwide remote"
    ]):
        return "Internacional"

    return "Por confirmar"


def identificar_abrangencia(localizacao, texto):
    conteudo = (texto or "").lower()

    if localizacao == "Moçambique":
        return "Nacional"

    if localizacao in ["África", "Etiópia", "África do Sul",
                       "Quénia", "Nigéria", "Angola"]:
        return "Africana"

    if any(p in conteudo for p in [
        "worldwide", "anywhere in the world",
        "global applicants", "all countries"
    ]):
        return "Internacional"

    return "A confirmar"


def identificar_elegibilidade(texto):
    conteudo = (texto or "").lower()

    if any(p in conteudo for p in [
        "citizens of any country",
        "all nationalities",
        "open to all nationalities",
        "qualquer nacionalidade",
        "todos os países"
    ]):
        return "Aberta a várias nacionalidades; confirmar condições"

    if any(p in conteudo for p in [
        "citizens of african union member states",
        "cidadãos dos estados-membros da união africana"
    ]):
        return "Cidadãos dos Estados-Membros da União Africana"

    if "moçambique" in conteudo or "mozambique" in conteudo:
        return "Moçambique mencionado na fonte; confirmar requisitos"

    return "A confirmar para candidatos de Moçambique"


def extrair_prazo(texto):
    conteudo = texto or ""

    padroes = [
        r"(\d{1,2})\s+de\s+([a-zçã]+)\s+de\s+(\d{4})",
        r"(\d{1,2})/(\d{1,2})/(\d{4})"
    ]

    for resultado in re.finditer(padroes[0], conteudo, re.I):
        dia = int(resultado.group(1))
        mes = MESES.get(resultado.group(2).lower())
        ano = int(resultado.group(3))

        if mes:
            try:
                data = date(ano, mes, dia)
                return data.strftime("%d/%m/%Y")
            except ValueError:
                pass

    for resultado in re.finditer(padroes[1], conteudo):
        dia, mes, ano = map(int, resultado.groups())

        try:
            data = date(ano, mes, dia)
            return data.strftime("%d/%m/%Y")
        except ValueError:
            pass

    return "Por confirmar"


def verificar_prazo(prazo):
    if prazo == "Por confirmar":
        return "prazo_a_confirmar"

    try:
        data = datetime.strptime(
            prazo, "%d/%m/%Y"
        ).date()

        if data < HOJE:
            return "suspeita_expirada"

        return "aguarda_revisao"

    except ValueError:
        return "prazo_a_confirmar"


def resolver_link(url):
    if not url:
        return ""

    try:
        resposta = sessao.get(
            url,
            timeout=20,
            allow_redirects=True,
            stream=True
        )
        destino = resposta.url
        resposta.close()

        if destino and destino.startswith("http"):
            return destino

    except Exception:
        pass

    return url


def extrair_link_inscricao(sopa, url_pagina):
    principal = area_principal(sopa)

    palavras = [
        "inscreve", "inscrição", "inscricao",
        "candidatura", "candidatar", "apply",
        "register", "registration", "careers"
    ]

    for link in principal.find_all("a", href=True):
        endereco = urljoin(url_pagina, link["href"])
        texto_link = link.get_text(" ", strip=True).lower()

        if any(p in texto_link for p in palavras):
            destino = resolver_link(endereco)

            if destino and destino != url_pagina:
                return destino

        if "lnkd.in/" in endereco.lower():
            return resolver_link(endereco)

    return ""

def recolher_portal():
    oportunidades = []
    erros = []

    try:
        html = obter_pagina(PORTAL_LISTA)
        sopa = BeautifulSoup(html, "html.parser")

        urls = []

        for link in sopa.find_all("a", href=True):
            endereco = urljoin(PORTAL_LISTA, link["href"])

            if "/oportunidades/" in urlparse(endereco).path:
                if endereco not in urls:
                    urls.append(endereco)

        for url in urls[:150]:
            try:
                pagina = obter_pagina(url)
                detalhe = BeautifulSoup(pagina, "html.parser")
                principal = area_principal(detalhe)

                titulo_tag = (
                    principal.find("h1")
                    or principal.find("h2")
                    or detalhe.find("title")
                )

                titulo = (
                    titulo_tag.get_text(" ", strip=True)
                    if titulo_tag else "Oportunidade sem título"
                )

                texto = limpar_texto(str(principal))

                if len(texto) < 40:
                    continue

                categoria, tipo = classificar_oportunidade(
                    titulo, texto
                )

                localizacao = identificar_localizacao(texto)
                abrangencia = identificar_abrangencia(
                    localizacao, texto
                )
                elegibilidade = identificar_elegibilidade(texto)

                prazo = extrair_prazo(texto)
                estado_prazo = verificar_prazo(prazo)

                link_inscricao = extrair_link_inscricao(
                    detalhe, url
                )

                if (
                    "readytowork" in titulo.lower()
                    or "ready to work" in titulo.lower()
                ):
                    categoria = "Formação"
                    tipo = "Formação profissional"

                    if not link_inscricao and "lnkd.in/eMpEnrdq" in pagina:
                        link_inscricao = (
                            "https://readytowork-absa.flowmz.com/pt"
                            "?cmpid=SMPA_gJAtO7"
                        )

                entidade = "Por confirmar"

                entidades = [
                    ("absa", "Absa Bank Moçambique"),
                    ("união africana", "União Africana"),
                    ("african union", "União Africana"),
                    ("african leadership academy",
                     "African Leadership Academy"),
                    ("pnud", "Programa das Nações Unidas para o Desenvolvimento"),
                    ("united nations development programme",
                     "Programa das Nações Unidas para o Desenvolvimento"),
                    ("bci", "BCI"),
                    ("friedrich-ebert", "Fundação Friedrich Ebert")
                ]

                texto_entidade = texto.lower()

                for palavra, nome in entidades:
                    if palavra in texto_entidade:
                        entidade = nome
                        break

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
                        "Recolhida automaticamente. Confirmar "
                        "localização, elegibilidade, prazo e link "
                        "antes de aprovar."
                    ),
                    "texto_fonte": texto[:6000]
                }

                oportunidades.append(oportunidade)

            except Exception as erro:
                erros.append(f"{url}: {erro}")

    except Exception as erro:
        erros.append(f"Portal da Juventude: {erro}")

    return oportunidades, erros


def recolher_trabalho_remoto():
    oportunidades = []
    erros = []

    try:
        xml = obter_pagina(RSS_REMOTO)
        raiz = ET.fromstring(xml)

        for item in raiz.findall(".//item")[:60]:
            titulo = item.findtext(
                "title", default="Emprego remoto"
            ).strip()

            url = item.findtext(
                "link", default=""
            ).strip()

            descricao_html = item.findtext(
                "description", default=""
            )

            if not url:
                continue

            sopa = BeautifulSoup(
                descricao_html, "html.parser"
            )

            descricao = limpar_texto(descricao_html)
            link_inscricao = ""

            for link in sopa.find_all("a", href=True):
                endereco = urljoin(url, link["href"])
                texto_link = link.get_text(
                    " ", strip=True
                ).lower()

                if any(p in texto_link for p in [
                    "apply", "application",
                    "careers", "apply now"
                ]):
                    link_inscricao = endereco
                    break

            if not link_inscricao:
                encontrados = re.findall(
                    r'https?://[^\s"<>]+',
                    descricao_html
                )

                for endereco in encontrados:
                    if any(p in endereco.lower() for p in [
                        "career", "apply", "application"
                    ]):
                        link_inscricao = endereco.rstrip(".,)")
                        break

            oportunidades.append({
                "id": gerar_id(url),
                "titulo": titulo,
                "categoria": "Emprego",
                "tipo_oportunidade": "Trabalho remoto",
                "entidade": titulo.split(":")[0][:100],
                "localizacao": "Internacional — remoto",
                "abrangencia": "Internacional",
                "elegibilidade": (
                    "A confirmar para candidatos de Moçambique"
                ),
                "prazo": "Por confirmar",
                "url_original": url,
                "url_inscricao": link_inscricao,
                "fonte": "We Work Remotely",
                "capturado_em": agora(),
                "status": "prazo_a_confirmar",
                "status_aprovacao": "pendente",
                "observacao_revisao": (
                    "Confirmar países elegíveis, condições, "
                    "prazo e link de candidatura."
                ),
                "texto_fonte": descricao[:6000]
            })

    except Exception as erro:
        erros.append(f"We Work Remotely: {erro}")

    return oportunidades, erros


def guardar_oportunidades(novas, erros):
    dados = carregar_pendentes()
    antigas = dados.get("oportunidades", [])

    por_url = {}

    for item in antigas:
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
            combinado = {**antiga, **item}

            # Preservar decisões humanas.
            combinado["status_aprovacao"] = antiga.get(
                "status_aprovacao", "pendente"
            )

            combinado["status"] = antiga.get(
                "status", item.get("status")
            )

            combinado["observacao_revisao"] = antiga.get(
                "observacao_revisao",
                item.get("observacao_revisao", "")
            )

            # Preservar um link manual já confirmado.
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

    PASTA_DADOS.mkdir(parents=True, exist_ok=True)

    temporario = FICHEIRO_PENDENTES.with_suffix(".tmp")

    with open(temporario, "w", encoding="utf-8") as ficheiro:
        json.dump(
            dados,
            ficheiro,
            ensure_ascii=False,
            indent=2
        )

    temporario.replace(FICHEIRO_PENDENTES)

    print("Novas oportunidades:", adicionadas)
    print("Oportunidades actualizadas:", atualizadas)
    print("Total guardado:", len(dados["oportunidades"]))
    print("Erros:", len(erros))

    for erro in erros:
        print("ERRO:", erro)


def main():
    print("A iniciar pesquisa de oportunidades...")

    portal, erros_portal = recolher_portal()
    remoto, erros_remoto = recolher_trabalho_remoto()

    novas = portal + remoto
    erros = erros_portal + erros_remoto

    if not novas and len(erros) >= 2:
        raise RuntimeError(
            "Todas as fontes falharam. Dados anteriores preservados."
        )

    guardar_oportunidades(novas, erros)

    print("Recolha concluída.")
    print("A aprovação continua a ser exclusivamente manual.")


if __name__ == "__main__":
    main()
