import json
import hashlib
import re
import os
from datetime import datetime, timezone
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

CABECALHOS = {
    "User-Agent": "Mozilla/5.0 (compatible; LivreDaPobrezaBot/1.0)"
}

sessao = requests.Session()
sessao.headers.update(CABECALHOS)


def agora():
    return datetime.now(timezone.utc).isoformat()


def obter_pagina(url, timeout=25):
    resposta = sessao.get(url, timeout=timeout)
    resposta.raise_for_status()
    return resposta.text


def limpar_texto(html):
    sopa = BeautifulSoup(html or "", "html.parser")

    for elemento in sopa(["script", "style", "noscript", "footer", "nav"]):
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
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]


def carregar_pendentes():
    if not FICHEIRO_PENDENTES.exists():
        return {
            "ultima_atualizacao": None,
            "oportunidades": []
        }

    try:
        with open(FICHEIRO_PENDENTES, "r", encoding="utf-8") as ficheiro:
            dados = json.load(ficheiro)

        if isinstance(dados, list):
            return {
                "ultima_atualizacao": None,
                "oportunidades": dados
            }

        if not isinstance(dados, dict):
            raise ValueError("Formato inválido")

        dados.setdefault("oportunidades", [])
        return dados

    except Exception as erro:
        raise RuntimeError(
            f"Não foi possível ler pendentes.json: {erro}"
        )


def classificar_oportunidade(titulo, texto):
    titulo_limpo = (titulo or "").lower()
    texto_limpo = (texto or "").lower()

    # A classificação dá prioridade ao título.
    # Isto evita que palavras do rodapé alterem a categoria.

    if any(p in titulo_limpo for p in [
        "read to work", "readytowork", "curso", "formação",
        "formacao", "capacitação", "capacitacao"
    ]):
        return "Formação", "Formação profissional"

    if any(p in titulo_limpo for p in [
        "bolsa", "scholarship", "fellowship"
    ]):
        return "Bolsas", "Bolsa de estudo"

    if any(p in titulo_limpo for p in [
        "estágio", "estagio", "internship", "trainee"
    ]):
        return "Estágio", "Estágio"

    if any(p in titulo_limpo for p in [
        "concurso", "competição", "competicao", "prémio",
        "premio", "challenge"
    ]):
        return "Concursos", "Concurso"

    if any(p in titulo_limpo for p in [
        "empreendedor", "financiamento", "subvenção",
        "subvencao", "grant", "startup"
    ]):
        return "Empreendedorismo", "Empreendedorismo e financiamento"

    if any(p in titulo_limpo for p in [
        "remote", "remoto", "work from home"
    ]):
        return "Emprego", "Trabalho remoto"

    if any(p in titulo_limpo for p in [
        "emprego", "vaga", "job", "marketing", "developer",
        "manager", "sales", "specialist", "general counsel"
    ]):
        return "Emprego", "Emprego"

    # Só usa o texto da oportunidade se o título não for suficiente.
    if any(p in texto_limpo[:1800] for p in [
        "bolsa de estudo", "scholarship"
    ]):
        return "Bolsas", "Bolsa de estudo"

    if any(p in texto_limpo[:1800] for p in [
        "formação profissional", "curso de formação"
    ]):
        return "Formação", "Formação profissional"

    return "Oportunidade", "Por classificar"


def extrair_prazo(texto):
    padroes = [
        r"até\s+\d{1,2}\s+de\s+\w+\s+de\s+\d{4}",
        r"até\s+\d{1,2}/\d{1,2}/\d{4}",
        r"prazo.{0,40}\d{1,2}\s+de\s+\w+\s+de\s+\d{4}"
    ]

    for padrao in padroes:
        resultado = re.search(padrao, texto or "", re.IGNORECASE)
        if resultado:
            return resultado.group(0)

    return "Por confirmar"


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
        "register", "registration", "enrol"
    ]

    candidatos = []

    for link in principal.find_all("a", href=True):
        href = urljoin(url_pagina, link["href"])
        texto_link = " ".join(link.stripped_strings).lower()
        endereco = href.lower()

        if any(p in texto_link for p in palavras):
            candidatos.append(href)
        elif "lnkd.in/" in endereco:
            candidatos.append(href)

    for link in candidatos:
        destino = resolver_link(link)

        if destino and destino != url_pagina:
            return destino

        return ""


def recolher_portal():
    oportunidades = []
    erros = []

    try:
        html = obter_pagina(PORTAL_LISTA)
        sopa = BeautifulSoup(html, "html.parser")

        links = sopa.find_all("a", href=True)

        urls = []

        for link in links:
            href = urljoin(PORTAL_LISTA, link["href"])

            if "/oportunidades/" in href or "/oportunidades/" in urlparse(href).path:
                if href not in urls:
                    urls.append(href)

        # Também reconhece páginas com identificadores usados pelo portal.
        for link in links:
            href = urljoin(PORTAL, link["href"])

            if "/oportunidades/" in href and href not in urls:
                urls.append(href)

        for url in urls[:100]:
            try:
                pagina = obter_pagina(url)
                detalhe = BeautifulSoup(pagina, "html.parser")
                principal = area_principal(detalhe)

                titulo_tag = (
                    principal.find(["h1", "h2"])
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

                link_inscricao = extrair_link_inscricao(
                    detalhe, url
                )

                # Preserva o link curto conhecido do ReadyToWork
                # caso o portal não disponibilize o destino no HTML.
                if (
                    "readytowork" in titulo.lower()
                    or "ready to work" in titulo.lower()
                ):
                    if not link_inscricao and "lnkd.in/eMpEnrdq" in pagina:
                        link_inscricao = (
                            "https://readytowork-absa.flowmz.com/pt"
                            "?cmpid=SMPA_gJAtO7"
                        )

                    categoria = "Formação"
                    tipo = "Formação profissional"

                entidade = "Por confirmar"

                if "absa" in texto.lower():
                    entidade = "Absa Bank Moçambique"
                elif "universidade" in texto.lower():
                    entidade = "Instituição de ensino"
                elif "governo" in texto.lower():
                    entidade = "Entidade governamental"

                prazo = extrair_prazo(texto)

                oportunidade = {
                    "id": gerar_id(url),
                    "titulo": titulo,
                    "categoria": categoria,
                    "tipo_oportunidade": tipo,
                    "entidade": entidade,
                    "localizacao": "Moçambique",
                    "abrangencia": "Nacional",
                    "elegibilidade": "A confirmar",
                    "prazo": prazo,
                    "url_original": url,
                    "url_inscricao": link_inscricao or "",
                    "fonte": "Portal da Juventude de Moçambique",
                    "capturado_em": agora(),
                    "status": "aguarda_revisao",
                    "status_aprovacao": "pendente",
                    "observacao_revisao": (
                        "Oportunidade recolhida automaticamente. "
                        "Confirmar categoria, prazo, elegibilidade "
                        "e link de inscrição antes da aprovação."
                    ),
                    "texto_fonte": texto[:5000]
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

        for item in raiz.findall(".//item")[:50]:
            titulo = item.findtext("title", default="Emprego remoto")
            url = item.findtext("link", default="").strip()
            descricao_html = item.findtext("description", default="")

            if not url:
                continue

            descricao = limpar_texto(descricao_html)

            sopa = BeautifulSoup(descricao_html, "html.parser")
            link_candidatura = ""

            for link in sopa.find_all("a", href=True):
                href = urljoin(url, link["href"])
                texto_link = link.get_text(" ", strip=True).lower()

                if any(p in texto_link for p in [
                    "apply", "application", "careers",
                    "candidatura", "candidatar"
                ]):
                    link_candidatura = href
                    break

            # Procura também ligações de candidatura no texto.
            if not link_candidatura:
                encontrados = re.findall(
                    r'https?://[^\s"<>]+',
                    descricao_html
                )

                for endereco in encontrados:
                    if any(p in endereco.lower() for p in [
                        "career", "apply", "application"
                    ]):
                        link_candidatura = endereco.rstrip(".,)")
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
                "url_inscricao": link_candidatura or "",
                "fonte": "We Work Remotely",
                "capturado_em": agora(),
                "status": "aguarda_revisao",
                "status_aprovacao": "pendente",
                "observacao_revisao": (
                    "Vaga internacional recolhida automaticamente. "
                    "Confirmar país elegível, prazo, condições "
                    "e link de candidatura."
                ),
                "texto_fonte": descricao[:5000]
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
            # Preserva decisões e notas feitas manualmente.
            item["status_aprovacao"] = antiga.get(
                "status_aprovacao", "pendente"
            )

            item["status"] = antiga.get(
                "status", "aguarda_revisao"
            )

            item["observacao_revisao"] = antiga.get(
                "observacao_revisao",
                item["observacao_revisao"]
            )

            if antiga.get("url_inscricao") and not item.get("url_inscricao"):
                item["url_inscricao"] = antiga["url_inscricao"]

            # Não altera uma aprovação ou rejeição manual.
            por_url[url] = item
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

    print(f"Oportunidades novas: {adicionadas}")
    print(f"Oportunidades actualizadas: {atualizadas}")
    print(f"Total guardado: {len(dados['oportunidades'])}")
    print(f"Erros de recolha: {len(erros)}")

    for erro in erros:
        print("ERRO:", erro)


def main():
    print("A iniciar recolha de oportunidades...")

    portal, erros_portal = recolher_portal()
    remoto, erros_remoto = recolher_trabalho_remoto()

    novas = portal + remoto
    erros = erros_portal + erros_remoto

    if not novas and len(erros) >= 2:
        raise RuntimeError(
            "As fontes falharam. O ficheiro não será actualizado."
        )

    guardar_oportunidades(novas, erros)

    print("Recolha concluída.")
    print("As oportunidades continuam pendentes de aprovação manual.")


if __name__ == "__main__":
    main()  
