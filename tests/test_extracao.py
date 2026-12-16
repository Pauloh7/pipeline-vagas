"""Casos tirados dos gabaritos de extracao/ (16/12/2026)."""
from extracao.esquema import Habilidade, Requisitos, partes_do_nome, validar
from extracao.senioridade import senioridade_do_titulo


def test_partes_do_nome():
    assert partes_do_nome("Python, PyTorch, Hugging Face") == ["Python", "PyTorch", "Hugging Face"]
    assert partes_do_nome("English (language)") == ["English"]
    assert partes_do_nome("Embedded Systems Experience") == ["Embedded Systems"]
    assert partes_do_nome("Looker, etc.") == ["Looker"]
    assert partes_do_nome("Excel/Sheets") == ["Excel", "Sheets"]
    assert partes_do_nome("GD&T") == ["GD&T"]
    assert partes_do_nome("pre/post deployment measurement") == ["pre/post deployment measurement"]
    assert partes_do_nome("CI/CD") == ["CI/CD"]
    assert partes_do_nome("Excel/Sheets") == ["Excel", "Sheets"]
    assert partes_do_nome("complex_web_application_platforms") == ["complex web application platforms"]


def _req(*skills, anos=None, trecho_anos=None):
    return Requisitos(
        skills=[Habilidade(evidence=e, skill=s, category="tool", required=True) for s, e in skills],
        seniority="not_stated",
        years_evidence=trecho_anos,
        min_years_experience=anos,
        education="not_stated",
    )


TEXTO = "Strong Python, PyTorch and Hugging Face. 5 to 7 years of experience. Must be 21 years of age."


def test_habilidade_sem_trecho_no_texto_e_rejeitada():
    r = validar(_req(("Kubernetes", "Kubernetes experience")), TEXTO)
    assert r["habilidades"] == []
    assert r["habilidades_rejeitadas"][0]["motivo"] == "sem_evidencia"


def test_nome_que_nao_esta_no_trecho_e_rejeitado():
    # parafrase: o trecho existe, mas o nome não está nele
    r = validar(_req(("Deep Learning Frameworks", "Strong Python, PyTorch and Hugging Face")), TEXTO)
    assert r["habilidades"] == []


def test_lista_vira_itens_com_evidencia():
    r = validar(_req(("Python, PyTorch, Hugging Face", "Strong Python, PyTorch and Hugging Face")), TEXTO)
    assert [h["habilidade"] for h in r["habilidades"]] == ["Python", "PyTorch", "Hugging Face"]


def test_diploma_e_anos_nao_sao_habilidade():
    r = validar(_req(("Bachelor's Degree", "Strong Python"), ("Years of Experience", "years of experience")), TEXTO)
    assert r["habilidades"] == []


def test_anos_exigem_numero_no_trecho():
    assert validar(_req(anos=5, trecho_anos="5 to 7 years of experience"), TEXTO)["anos_experiencia_min"] == 5
    r = validar(_req(anos=6, trecho_anos="5 to 7 years of experience"), TEXTO)
    assert r["anos_experiencia_min"] is None and r["anos_experiencia_rejeitado"] == 6


def test_senioridade_pelo_titulo():
    assert senioridade_do_titulo("(Senior) QA Test Engineer") == "senior"
    assert senioridade_do_titulo("#6 Data Developer SSr (IoT)") == "mid"
    assert senioridade_do_titulo("Mid-Market Sales Executive") == "not_stated"
    assert senioridade_do_titulo("Account Manager") == "not_stated"
    assert senioridade_do_titulo("Manager, Schedule and Cost Control") == "manager"
    assert senioridade_do_titulo("Head of New Media") == "director"
    assert senioridade_do_titulo("Breakout Airtable Automation Specialist") == "not_stated"


def test_siglas_com_barra_nao_separam():
    assert partes_do_nome("A/B testing") == ["A/B testing"]
    assert partes_do_nome("CI/CD pipelines") == ["CI/CD pipelines"]
    assert partes_do_nome("UI/UX design, Figma") == ["UI/UX design", "Figma"]
    assert partes_do_nome("TCP/IP") == ["TCP/IP"]
