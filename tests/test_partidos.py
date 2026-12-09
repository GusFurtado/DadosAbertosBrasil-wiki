from datetime import date

from dab_wiki.datasets.partidos import Partidos


def test_extrair(brutos):
    partidos = Partidos().gerar(brutos("partidos")).dados
    ativos = {p.sigla: p for p in partidos if p.ativo}
    assert ativos["PT"].numero == 13
    assert ativos["PT"].data_registro == date(1982, 2, 11)
    patriota = next(p for p in partidos if p.sigla == "PATRIOTA")
    assert not patriota.ativo
    assert patriota.ano_extincao == 2023
    assert "PRD" in patriota.situacao
    assert {p.periodo for p in partidos if not p.ativo} >= {"Império (1822-1889)", "Era Vargas (1930-1937/45)"}


def test_sucessao_texto():
    from dab_wiki.datasets.partidos import sucessao_texto

    assert sucessao_texto("Fundiu-se com o PSL para formar o UNIÃO") == ([("", "UNIÃO"), ("PSL", "UNIÃO")], False)
    assert sucessao_texto("Fundido ao PPR para formar o PPB (atual Progressistas)")[0] == [("", "PPB"), ("PPR", "PPB")]
    assert sucessao_texto("Incorporado ao PODE") == ([("", "PODE")], False)
    assert sucessao_texto("Incorporou-se ao PTdoB") == ([("", "PTdoB")], False)
    assert sucessao_texto("Fundiu-se com o PDT") == ([("", "PDT")], False)
    assert sucessao_texto("Extinto, posteriormente reorganizado como PRTB") == ([("", "PRTB")], False)
    assert sucessao_texto("Renomeado como Partido Trabalhista Nacional em 1986. Extinto definitivamente em 1989") == (
        [("", "Partido Trabalhista Nacional")],
        False,
    )
    # sem sucessão, ou mais de um evento no mesmo texto: nada é inferido
    assert sucessao_texto("Sem registro definitivo") == ([], False)
    assert sucessao_texto(None) == ([], False)
    assert sucessao_texto(
        "Fundiu-se ao PTR em 1993 para formar o PP. Refundado em 1996, incorporou-se ao PL em 2003"
    ) == (
        [],
        True,
    )


def test_sucessao_wikidata(brutos):
    # P1366 e P1365 são o mesmo fato visto dos dois lados: preencher um deles basta
    partidos = {p.artigo: p for p in Partidos().gerar(brutos("partidos")).dados if p.artigo}
    assert partidos["Ação Integralista Brasileira"].sucessores == ["Partido de Representação Popular"]
    assert partidos["Partido de Representação Popular"].antecessores == ["Ação Integralista Brasileira"]
    prd = partidos["Partido Renovação Democrática"]
    assert prd.antecessores == ["Partido Trabalhista Brasileiro (1979)", "Patriota (Brasil)"]
    assert prd.sucessores == []
