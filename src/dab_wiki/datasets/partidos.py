import re
from datetime import date

from dab_wiki.base import Dataset, Fonte, Registro
from dab_wiki.datasets._wikidata import referencia_wikipedia
from dab_wiki.mediawiki import Pagina
from dab_wiki.tabela import datas, encontrar_tabela, encontrar_tabelas, limpar, vazio
from dab_wiki.wikidata import consultar, qid

ATIVOS = "Lista de partidos políticos do Brasil"
EXTINTOS = "Lista de partidos políticos brasileiros extintos"

# Partidos brasileiros no Wikidata, com quem os sucedeu e quem eles sucederam: substituído por (P1366),
# fundido em (P7888) e seguido por (P156) apontam para a frente; substituiu (P1365) e precedido por (P155), para trás.
CONSULTA = """
SELECT ?item ?artigo ?propriedade ?relacao ?outro ?outro_artigo ?outro_nome
WHERE {
  ?item wdt:P31/wdt:P279* wd:Q7278 ; wdt:P17 wd:Q155 .
  ?a schema:about ?item; schema:isPartOf <https://pt.wikipedia.org/>; schema:name ?artigo .
  OPTIONAL {
    VALUES (?p ?relacao) {
      (wdt:P1366 "sucessor") (wdt:P7888 "sucessor") (wdt:P156 "sucessor")
      (wdt:P1365 "antecessor") (wdt:P155 "antecessor")
    }
    ?item ?p ?outro .
    BIND(STRAFTER(STR(?p), "/direct/") AS ?propriedade)
    OPTIONAL { ?outro rdfs:label ?outro_nome FILTER(LANG(?outro_nome) = "pt") }
    OPTIONAL { ?oa schema:about ?outro; schema:isPartOf <https://pt.wikipedia.org/>; schema:name ?outro_artigo }
  }
}
"""


class Partido(Registro):
    nome: str
    artigo: str | None
    sigla: str | None
    numero: int | None
    ativo: bool
    periodo: str
    ano_fundacao: int | None
    data_criacao: date | None
    data_registro: date | None
    ano_extincao: int | None
    situacao: str | None
    sucessores: list[str]
    antecessores: list[str]


def _ano(texto: str) -> int | None:
    m = re.search(r"\b1[89]\d{2}\b|\b20\d{2}\b", texto)
    return int(m.group()) if m else None


def _numero(texto: str) -> int | None:
    return int(texto) if texto.strip().isdigit() else None


def _opcional(texto: str) -> str | None:
    return None if vazio(texto) else limpar(texto).replace("\n", " ")


def ativos(pagina: Pagina) -> list[Partido]:
    df = encontrar_tabela(pagina, ["Nome", "Sigla", "Número eleitoral", "Data de criação", "Data de registro"])
    registros = []
    for _, linha in df.iterrows():
        criacao = datas(linha["Data de criação"])
        registro = datas(linha["Data de registro"])
        registros.append(
            Partido(
                nome=linha["Nome"],
                artigo=linha["Nome"].link,
                sigla=_opcional(linha["Sigla"]),
                numero=_numero(linha["Número eleitoral"]),
                ativo=True,
                periodo="Em atividade",
                ano_fundacao=criacao[0].year if criacao else None,
                data_criacao=criacao[0] if criacao else None,
                data_registro=registro[0] if registro else None,
                ano_extincao=None,
                situacao=None,
                sucessores=[],
                antecessores=[],
            )
        )
    return registros


def extintos(pagina: Pagina) -> list[Partido]:
    registros = []
    tabelas = encontrar_tabelas(
        pagina, ["Nome.1", "Fundação", "Dissolução"], opcionais=["Sigla", "Número eleitoral", "Situação", "Notas"]
    )
    for df in tabelas:
        for _, linha in df.iterrows():
            registros.append(
                Partido(
                    nome=linha["Nome.1"],
                    artigo=linha["Nome.1"].link,
                    sigla=_opcional(linha["Sigla"]),
                    numero=_numero(linha["Número eleitoral"]),
                    ativo=False,
                    periodo=df.attrs["secao"],
                    ano_fundacao=_ano(linha["Fundação"]),
                    data_criacao=None,
                    data_registro=None,
                    ano_extincao=_ano(linha["Dissolução"]),
                    situacao=_opcional(linha["Situação"]) or _opcional(linha["Notas"]),
                    sucessores=[],
                    antecessores=[],
                )
            )
    return registros


# ------------------------------------------------------------- sucessão (Wikidata P1366/P1365)

_PARTIDO = r"([^\s,.;()]+)"
_FUSAO = re.compile(rf"(?:Fundiu-se|Fundido)\s+(?:com\s+o|ao|a)\s+{_PARTIDO}\s+para\s+formar\s+o\s+{_PARTIDO}", re.I)
_INCORPORACAO = re.compile(rf"Incorporou-se\s+(?:ao|a)\s+{_PARTIDO}|Incorporado\s+(?:ao|a)\s+{_PARTIDO}", re.I)
_FUSAO_SIMPLES = re.compile(rf"Fundiu-se\s+(?:com\s+o|ao)\s+{_PARTIDO}\s*$", re.I)
_RENOMEACAO = re.compile(
    rf"Renomeado\s+como\s+((?:Partido\s+)?[^,.;]+?)(?:\s+em\s+\d{{4}})?(?:[.,;]|$)|reorganizado\s+(?:no|como)\s+{_PARTIDO}",
    re.I,
)
_PALAVRAS = re.compile(r"fundiu|fundido|incorpor|tornou|renomeado|reorganiz", re.I)


def sucessao_texto(situacao: str | None) -> tuple[list[tuple[str, str]], bool]:
    """Pares `(partido, sucessor)` que o texto da coluna Situação afirma, com `None` no lugar do partido da linha.

    O segundo valor indica que o texto fala de sucessão mas não foi interpretado (vai para o relatório).
    """

    if not situacao:
        return [], False
    if len(_PALAVRAS.findall(situacao)) > 1:  # mais de um evento no mesmo texto: não arrisca
        return [], True
    if m := _FUSAO.search(situacao):
        return [("", m[2]), (m[1], m[2])], False
    if m := _INCORPORACAO.search(situacao):
        return [("", m[1] or m[2])], False
    if m := _FUSAO_SIMPLES.search(situacao):
        return [("", m[1])], False
    if m := _RENOMEACAO.search(situacao):
        return [("", (m[1] or m[2]).strip())], False
    return [], bool(_PALAVRAS.search(situacao))


class Partidos(Dataset):
    nome = "partidos"
    descricao = "Partidos políticos brasileiros em atividade e extintos, desde o Império."
    paginas = [ATIVOS, EXTINTOS]
    modelo = Partido
    chave = ("periodo", "nome", "ano_fundacao")

    def buscar(self) -> dict:
        return {**super().buscar(), "wikidata": consultar(CONSULTA)}

    def fontes(self, brutos: dict) -> list[Fonte]:
        wikidata = Fonte(titulo="Wikidata", url="https://query.wikidata.org/", consulta=CONSULTA.strip())
        return [*super().fontes(brutos), wikidata]

    def processar(self, brutos: dict) -> list[Partido]:
        registros = super().processar(brutos)
        sucessores, antecessores = _sucessao(brutos["wikidata"])
        return [
            r.model_copy(
                update={
                    "sucessores": sorted(sucessores.get(r.artigo, ())),
                    "antecessores": sorted(antecessores.get(r.artigo, ())),
                }
            )
            for r in registros
        ]

    def extrair(self, paginas: dict[str, Pagina]) -> list[Partido]:
        return ativos(paginas[ATIVOS]) + extintos(paginas[EXTINTOS])

    def validar_conjunto(self, registros: list[Partido]) -> None:
        n_ativos = sum(r.ativo for r in registros)
        if not 20 <= n_ativos <= 45:
            raise ValueError(f"{n_ativos} partidos ativos: a tabela provavelmente mudou")
        numeros = [r.numero for r in registros if r.ativo and r.numero]
        if len(numeros) != len(set(numeros)):
            raise ValueError("Número eleitoral repetido entre partidos ativos")

    # ---------------------------------------------------------------- lacunas

    def comandos_lacunas(self, brutos: dict) -> list[str]:
        return self._lacunas(brutos)[0]

    def relatorio_lacunas(self, brutos: dict) -> list[str]:
        return self._lacunas(brutos)[1]

    def _lacunas(self, brutos: dict) -> tuple[list[str], list[str]]:
        """Sucessões que a coluna Situação afirma e o Wikidata não tem (P1366 e P1365), para revisão manual.

        Só gera comando quando os dois partidos são encontrados sem ambiguidade; o resto vai ao relatório.
        """

        registros = Partidos.processar(self, brutos)
        itens = {linha["artigo"]: qid(linha["item"]) for linha in brutos["wikidata"]}
        # Afirmações existentes, sempre como (propriedade, antes, depois).
        existentes = set()
        for linha in brutos["wikidata"]:
            if "outro" not in linha:
                continue
            item, outro = qid(linha["item"]), qid(linha["outro"])
            antes, depois = (item, outro) if linha["relacao"] == "sucessor" else (outro, item)
            existentes.add((linha["propriedade"], antes, depois))
        revid = next((f.revid for f in Dataset.fontes(self, brutos) if f.titulo == EXTINTOS), None)
        ref = referencia_wikipedia(revid)

        def achar(texto: str, ano: int | None, origem: bool) -> list[Partido]:
            """Partidos com essa sigla ou nome cujas datas sejam compatíveis com o ano em que o da linha acabou."""

            alvo = texto.casefold()
            achados = [r for r in registros if (r.sigla or "").casefold() == alvo or r.nome.casefold() == alvo]
            if ano is None:
                return achados
            if origem:  # os que se fundiram acabaram na mesma época
                return [r for r in achados if r.ano_extincao is not None and abs(r.ano_extincao - ano) <= 2]
            # o sucessor existe depois (ou ainda existe) e não nasceu muito depois do fim do antecessor
            return [
                r
                for r in achados
                if (r.ano_extincao is None or r.ano_extincao >= ano) and (r.ano_fundacao or 0) <= ano + 2
            ]

        comandos: list[str] = []
        relatorio: list[str] = []
        for r in registros:
            pares, sem_interpretar = sucessao_texto(r.situacao)
            if sem_interpretar:
                relatorio.append(f"NÃO INTERPRETADO\t{r.nome} ({r.ano_fundacao})\t{r.situacao}")
            for origem, destino in pares:
                partidos_origem = [r] if not origem else achar(origem, r.ano_extincao, True)
                candidatos = achar(destino, r.ano_extincao, False)
                nomes = f"{origem or r.nome} → {destino}\t{r.situacao}"
                if len(partidos_origem) != 1 or len(candidatos) != 1:
                    relatorio.append(f"AMBÍGUO ({len(partidos_origem)}×{len(candidatos)})\t{nomes}")
                    continue
                a, b = itens.get(partidos_origem[0].artigo or ""), itens.get(candidatos[0].artigo or "")
                if not a or not b:
                    relatorio.append(f"SEM ITEM NO WIKIDATA\t{nomes}")
                else:
                    novos = _faltantes(a, b, existentes)
                    if not novos:
                        continue
                    prontos = [f"{x}\t{prop}\t{y}{ref}" for prop, x, y in novos]
                    comandos += [c for c in prontos if c not in comandos]
                    nomes_par = f"{partidos_origem[0].nome} → {candidatos[0].nome}"
                    linha = f"{' | '.join(f'{x} {prop} {y}' for prop, x, y in novos)}\t{nomes_par}\t{r.situacao}"
                    if linha not in relatorio:
                        relatorio.append(linha)
        return comandos, relatorio


def _faltantes(a: str, b: str, existentes: set[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    """Comandos `(propriedade, item, valor)` para registrar que `a` foi sucedido por `b`.

    `existentes` guarda `(propriedade, antes, depois)`. O Wikidata exige que P1366 (substituído por) no
    antecessor venha com P1365 (substituiu) no sucessor, e vice-versa. Se o par já tem "fundido em" (P7888)
    ou "seguido por" (P156/P155), não há nada a acrescentar.
    """

    if {("P7888", a, b), ("P156", a, b), ("P155", a, b)} & existentes:
        return []
    comandos = []
    if ("P1366", a, b) not in existentes:
        comandos.append(("P1366", a, b))
    if ("P1365", a, b) not in existentes:
        comandos.append(("P1365", b, a))
    return comandos


def _sucessao(linhas: list[dict[str, str]]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Sucessores e antecessores por artigo, tratando P1366 e P1365 como o mesmo fato visto dos dois lados."""

    nomes = {qid(linha["item"]): linha["artigo"] for linha in linhas}
    for linha in linhas:
        if "outro" in linha:
            nomes.setdefault(
                qid(linha["outro"]), linha.get("outro_artigo") or linha.get("outro_nome") or qid(linha["outro"])
            )
    sucessores: dict[str, set[str]] = {}
    antecessores: dict[str, set[str]] = {}
    for linha in linhas:
        if "outro" not in linha:
            continue
        a, b = qid(linha["item"]), qid(linha["outro"])
        antes, depois = (a, b) if linha["relacao"] == "sucessor" else (b, a)
        sucessores.setdefault(nomes[antes], set()).add(nomes[depois])
        antecessores.setdefault(nomes[depois], set()).add(nomes[antes])
    return sucessores, antecessores
