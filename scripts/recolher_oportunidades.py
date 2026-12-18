import json
import hashlib
import re
import xml.etree.ElementTree as ET

from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup


# ==========================================
# CONFIGURAÇÃO
# ==========================================

PORTAL = "https://www.juventude.mjd.gov.mz/oportunidades"
FEED_REMOTO = "https://weworkremotely.com/remote-jobs.rss"

FICHEIRO = Path("dados/pendentes.json")
FONTE_PORTAL = "Portal da Juventude de Moçambique"
FONTE_REMOTA = "We Work Remotely"

AGORA = datetime.now(timezone.utc)

MESES = {
    "janeiro": 1, "fevereiro": 2, "março": 3,
    "marco": 3, "abril": 4, "maio": 5,
    "junho": 6, "julho": 7, "agosto": 8,
    "setembro": 9, "outubro": 10,
    "novembro": 11, "dezembro": 12
}

sessao = requests.Session()

sessao.headers.update({
    "User-Agent": "Mozilla/5.0 LivreDaPobreza/4.0"
})

retry = Retry(
    total=3,
    connect=3,
    read=3,
    backoff_factor=2,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"],
    respect_retry_after_header=True
)

sessao.mount(
    "https://",
    HTTPAdapter(max_retries=retry)
)


# ==========================================
# FUNÇÕES GERAIS
# ==========================================

def obter(url):
    resposta = sessao.get(url, timeout=(20, 40))
    resposta.raise_for_status()
    return resposta


def limpar(valor):
    return re.sub(
        r"\s+",
        " ",
        str(valor or "")
    ).strip()


def criar_id(url):
    return hashlib.sha256(
        url.encode("utf-8")
    ).hexdigest()[:12]


def categoria_portal(titulo, texto):
    geral = (titulo + " " + texto).lower()

    if any(x in geral for x in [
        "estágio", "estagio", "estagiário", "estagiario"
    ]):
        return "Estágio"

    if any(x in geral for x in [
        "bolsa de estudo", "bolsa de estudos",
        "bolsas de estudo", "scholarship"
    ]):
        return "Bolsas e estudos"

    if any(x in geral for x in [
        "curso", "formação profissional",
        "formacao profissional", "capacitação",
        "capacitacao"
    ]):
        return "Formação"

    if any(x in geral for x in [
        "financiamento", "microcrédito",
        "microcredito", "linha de crédito",
        "linha de credito"
    ]):
        return "Financiamento"

    if any(x in geral for x in [
        "empreendedorismo", "empreendedor",
        "startup", "criação de negócio",
        "criacao de negocio"
    ]):
        return "Empreendedorismo"

    if "concurso" in geral:
        return "Concursos"

    if any(x in geral for x in [
        "emprego", "vaga de trabalho",
        "recrutamento", "contratação",
        "contratacao"
    ]):
        return "Emprego"

    return "Por classificar"


def extrair_prazo(texto):
    padrao = (
        r"(?:prazo|data\s+limite|candidaturas\s+até|"
        r"inscrições\s+até|inscricoes\s+ate)"
        r"\s*:?\s*"
        r"(\d{1,2}\s+de\s+"
        r"(?:janeiro|fevereiro|março|marco|abril|maio|"
        r"junho|julho|agosto|setembro|outubro|novembro|dezembro)"
        r"\s+de\s+\d{4})"
    )

    resultado = re.search(
        padrao,
        texto,
        re.IGNORECASE
    )

    if resultado:
        return limpar(resultado.group(1))

    return "Por confirmar"


def verificar_prazo(prazo, texto=""):
    geral = texto.lower()

    encerradas = [
        "candidaturas encerradas",
        "inscrições encerradas",
        "inscricoes encerradas",
        "prazo expirado",
        "candidaturas fechadas",
        "não aceita candidaturas",
        "nao aceita candidaturas"
    ]

    if any(x in geral for x in encerradas):
        return "suspeita_expirada"

    if prazo == "Por confirmar":
        return "prazo_a_confirmar"

    m = re.search(
        r"(\d{1,2})\s+de\s+(\w+)\s+de\s+(\d{4})",
        prazo,
        re.IGNORECASE
    )

    if not m:
        return "prazo_a_confirmar"

    dia = int(m.group(1))
    mes = m.group(2).lower()
    ano = int(m.group(3))

    if mes not in MESES:
        return "prazo_a_confirmar"

    try:
        limite = datetime(
            ano,
            MESES[mes],
            dia,
            tzinfo=timezone.utc
        )
    except ValueError:
        return "prazo_a_confirmar"

    if limite.date() < AGORA.date():
        return "suspeita_expirada"

    return "aguarda_revisao"


def carregar_anteriores():
    if not FICHEIRO.exists():
        return []

    try:
        dados = json.loads(
            FICHEIRO.read_text(encoding="utf-8")
        )

        lista = dados.get("oportunidades", [])

        if not isinstance(lista, list):
            raise ValueError("Lista inválida.")

        return lista

    except Exception as erro:
        raise RuntimeError(
            "Não foi possível ler pendentes.json. "
            "O ficheiro original será preservado. "
            + str(erro)
        )


# ==========================================
# FONTE 1 — PORTAL DA JUVENTUDE
# ==========================================

def recolher_portal(anteriores):
    encontrados = []

    pagina = obter(PORTAL)
    soup = BeautifulSoup(pagina.text, "html.parser")

    cabecalhos = soup.find_all(["h2", "h3"])

    secao = next(
        (
            h for h in cabecalhos
            if "em aberto" in h.get_text(
                " ",
                strip=True
            ).lower()
        ),
        None
    )

    if secao is None:
        raise RuntimeError(
            "Secção 'Em Aberto' não encontrada no Portal."
        )

    links = []

    for elemento in secao.find_all_next(["a", "h2", "h3"]):
        if elemento.name in ["h2", "h3"]:
            break

        url = urljoin(
            PORTAL,
            elemento.get("href", "")
        )

        p = urlparse(url)

        if (
            p.scheme == "https"
            and p.netloc == "www.juventude.mjd.gov.mz"
            and "/oportunidades/" in p.path
            and url not in links
        ):
            links.append(url)

    if not links:
        raise RuntimeError(
            "Nenhum link encontrado no Portal."
        )

    for url in links:
        try:
            detalhe = obter(url)
            soup_detalhe = BeautifulSoup(
                detalhe.text,
                "html.parser"
            )

            h1 = soup_detalhe.find("h1")

            if not h1:
                raise ValueError("Título não encontrado.")

            titulo = limpar(h1.get_text(" ", strip=True))
            texto = limpar(soup_detalhe.get_text(" ", strip=True))

            categoria = categoria_portal(titulo, texto)
            prazo = extrair_prazo(texto)
            estado = verificar_prazo(prazo, texto)

            entidade = "Por confirmar"

            entidades = [
                ("absa bank", "Absa Bank Moçambique"),
                ("união africana", "União Africana"),
                ("uniao africana", "União Africana"),
                ("world vision", "World Vision"),
                ("fundação micaia", "Fundação Micaia"),
                ("fundacao micaia", "Fundação Micaia"),
                ("bci", "BCI")
            ]

            texto_lower = texto.lower()

            for termo, nome in entidades:
                if termo in texto_lower:
                    entidade = nome
                    break

            item = {
                "id": criar_id(url),
                "titulo": titulo,
                "categoria": categoria,
                "tipo_oportunidade": categoria,
                "entidade": entidade,
                "localizacao": "Moçambique",
                "abrangencia": "Nacional",
                "elegibilidade": "Por confirmar",
                "prazo": prazo,
                "url_original": url,
                "url_inscricao": url,
                "fonte": FONTE_PORTAL,
                "capturado_em": AGORA.isoformat(),
                "status": estado,
                "status_aprovacao": "pendente",
                "observacao_revisao": "",
                "texto_fonte": texto[:5000]
            }

            if url in anteriores:
                antigo = anteriores[url]
                item.update(antigo)

                # Atualizar os dados recolhidos,
                # sem apagar a decisão humana.
                item.update({
                    "titulo": titulo,
                    "categoria": categoria,
                    "tipo_oportunidade": categoria,
                    "prazo": prazo,
                    "status": estado,
                    "texto_fonte": texto[:5000],
                    "capturado_em": AGORA.isoformat()
                })

            encontrados.append(item)

            print("PORTAL:", titulo)

        except Exception as erro:
            print("ERRO PORTAL:", url, str(erro))

            if url in anteriores:
                encontrados.append(anteriores[url])

    return encontrados


# ==========================================
# FONTE 2 — WE WORK REMOTELY RSS
# ==========================================

def recolher_trabalho_remoto(anteriores):
    encontrados = []

    resposta = obter(FEED_REMOTO)

    raiz = ET.fromstring(resposta.content)

    itens = raiz.findall(".//item")

    if not itens:
        raise RuntimeError(
            "O feed We Work Remotely não trouxe anúncios."
        )

    for entrada in itens:
        titulo = limpar(
            entrada.findtext("title", "")
        )

        url = limpar(
            entrada.findtext("link", "")
        )

        descricao = limpar(
            entrada.findtext("description", "")
        )

        empresa = limpar(
            entrada.findtext("company", "")
        )

        if not empresa:
            empresa = "Consultar anúncio original"

        p = urlparse(url)

        if (
            not titulo
            or p.scheme != "https"
            or p.netloc not in [
                "weworkremotely.com",
                "www.weworkremotely.com"
            ]
        ):
            continue

        texto = titulo + " " + descricao

        # O feed apresenta vagas remotas,
        # mas não garante que aceitem candidatos
        # residentes em Moçambique.

        item = {
            "id": criar_id(url),
            "titulo": titulo,
            "categoria": "Emprego",
            "tipo_oportunidade": "Trabalho remoto",
            "entidade": empresa,
            "localizacao": "Internacional — remoto",
            "abrangencia": "Internacional",
            "elegibilidade": "A confirmar para candidatos de Moçambique",
            "restricao_pais": "Consultar anúncio original",
            "prazo": "Por confirmar",
            "url_original": url,
            "url_inscricao": url,
            "fonte": FONTE_REMOTA,
            "capturado_em": AGORA.isoformat(),
            "status": "prazo_a_confirmar",
            "status_aprovacao": "pendente",
            "observacao_revisao": (
                "Confirmar se a empresa aceita candidatos "
                "residentes em Moçambique. Atribuir a fonte "
                "We Work Remotely na publicação."
            ),
            "texto_fonte": texto[:5000]
        }

        if url in anteriores:
            antigo = anteriores[url]
            item.update(antigo)

            item.update({
                "titulo": titulo,
                "texto_fonte": texto[:5000],
                "capturado_em": AGORA.isoformat()
            })

        encontrados.append(item)

    print(
        "WE WORK REMOTELY:",
        len(encontrados),
        "vagas encontradas"
    )

    return encontrados


# ==========================================
# EXECUÇÃO E PROTEÇÃO DOS DADOS
# ==========================================

anteriores_lista = carregar_anteriores()

anteriores = {}

for item in anteriores_lista:
    if isinstance(item, dict):
        url = item.get("url_original")

        if url:
            anteriores[url] = item

print("Registos anteriores:", len(anteriores))

recolhidas = []
erros = []

# Cada fonte é executada separadamente.
# Uma falha não apaga os dados da outra.

try:
    recolhidas.extend(
        recolher_portal(anteriores)
    )
except Exception as erro:
    erros.append("Portal da Juventude: " + str(erro))
    print("FALHA:", erros[-1])

try:
    recolhidas.extend(
        recolher_trabalho_remoto(anteriores)
    )
except Exception as erro:
    erros.append("We Work Remotely: " + str(erro))
    print("FALHA:", erros[-1])

# Preservar registos anteriores que não foram
# encontrados nesta execução.

urls_recolhidas = {
    item.get("url_original")
    for item in recolhidas
}

for url, item in anteriores.items():
    if url not in urls_recolhidas:
        recolhidas.append(item)

# Eliminar duplicados pelo URL original.

unicas = {}

for item in recolhidas:
    url = item.get("url_original")

    if url:
        unicas[url] = item

resultado = list(unicas.values())

if not resultado:
    raise RuntimeError(
        "Nenhuma oportunidade válida. "
        "O ficheiro anterior não será substituído."
    )

# Se todas as fontes falharem, não atualizar o ficheiro.
if erros and not recolhidas:
    raise RuntimeError(
        "Todas as fontes falharam. "
        "O ficheiro anterior será preservado."
    )

dados = {
    "ultima_atualizacao": AGORA.isoformat(),
    "oportunidades": resultado
}

conteudo = json.dumps(
    dados,
    ensure_ascii=False,
    indent=2
) + "\n"

# Validar JSON antes de gravar.

json.loads(conteudo)

FICHEIRO.parent.mkdir(
    parents=True,
    exist_ok=True
)

temporario = FICHEIRO.with_suffix(".tmp")

temporario.write_text(
    conteudo,
    encoding="utf-8"
)

temporario.replace(FICHEIRO)

print("--------------------------------")
print("RECOLHA CONCLUÍDA")
print("Total:", len(resultado))
print("Fontes com erros:", len(erros))
print("Aprovação automática: DESATIVADA")
print("Publicação automática: DESATIVADA")
print("--------------------------------")

for erro in erros:
    print("AVISO:", erro)
