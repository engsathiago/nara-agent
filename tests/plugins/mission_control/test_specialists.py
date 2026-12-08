from __future__ import annotations

import json

from plugins.mission_control.competence import CompetenceRegistry
from plugins.mission_control.specialists import (
    AgentFactory,
    LegiaoCatalog,
    ModelCandidate,
    ModelCapabilityRegistry,
    SkillCatalog,
    SpecialistResolver,
    pre_llm_specialist_context,
)


def _legiao(tmp_path):
    root = tmp_path / "legiao"
    (root / "data").mkdir(parents=True)
    agents = {"schemaVersion": 1, "agents": [
        {
            "id": "analista_dados", "nome": "Analista de Dados", "categoria": "Dados",
            "resumo": "Analisa planilha, dashboard e métricas para tomar decisão",
            "pedido": "quero entender minha planilha", "orquestrador": False, "encadeia": [],
        },
        {
            "id": "precificacao", "nome": "Engenheiro de Preço", "categoria": "Oferta",
            "resumo": "Calcula preço e margem", "pedido": "quanto devo cobrar",
            "orquestrador": False, "encadeia": [],
        },
    ]}
    commands = {"schemaVersion": 1, "commands": [
        {"name": "analista_dados", "description": "dados", "instructions": "SECRET-DATA-PROMPT"},
        {"name": "precificacao", "description": "preço", "instructions": "SECRET-PRICE-PROMPT"},
    ]}
    (root / "data" / "agents.json").write_text(json.dumps(agents), encoding="utf-8")
    (root / "data" / "commands.json").write_text(json.dumps(commands), encoding="utf-8")
    return LegiaoCatalog(root)


def _models():
    return ModelCapabilityRegistry([
        ModelCandidate("local", "text-small", True, False, False, 32000, 0.8),
        ModelCandidate("cloud", "vision-reasoning", True, True, True, 200000, 0.9),
    ])


def test_resolver_uses_metadata_then_loads_only_selected_prompt(tmp_path):
    resolver = SpecialistResolver(
        legiao=_legiao(tmp_path), skills=SkillCatalog(tmp_path / "skills"),
        competence=CompetenceRegistry(tmp_path / "competence.db"), models=_models())

    decision = resolver.resolve("analise minha planilha e o dashboard de vendas")
    serialized = json.dumps(decision)

    assert decision["decision"] == "specialist"
    assert decision["selected"]["specialist_id"] == "analista_dados"
    assert "SECRET-DATA-PROMPT" not in serialized
    loaded = resolver.load_selected("legiao", "analista_dados")
    assert loaded["instructions"] == "SECRET-DATA-PROMPT"
    assert loaded["prompt_hash"] == decision["selected"]["prompt_hash"]


def test_model_registry_respects_required_modalities(tmp_path):
    registry = _models()

    text = registry.select(requires_tools=True, requires_vision=False, min_context=1000)
    vision = registry.select(requires_tools=True, requires_vision=True, min_context=100000)

    assert text.model == "vision-reasoning"  # higher observed competence wins
    assert vision.model == "vision-reasoning"
    assert registry.select(requires_tools=True, requires_vision=True, min_context=300000) is None


def test_observed_specialist_competence_is_included_in_receipt(tmp_path):
    competence = CompetenceRegistry(tmp_path / "competence.db")
    competence.record_observation(
        "dados.planilha", {"skill": "analista_dados", "model": "vision-reasoning"}, 0.95,
        verified=True, evidence_artifact_ids=["sha256:proof"])
    resolver = SpecialistResolver(
        legiao=_legiao(tmp_path), skills=SkillCatalog(tmp_path / "skills"),
        competence=competence, models=_models())

    decision = resolver.resolve("analise dados da planilha")

    assert decision["observed_competence"][0]["state"] == "demonstrated"
    assert len(decision["decision_id"]) == 24


def test_agent_factory_emits_reproducible_bounded_worker_plan(tmp_path):
    resolver = SpecialistResolver(
        legiao=_legiao(tmp_path), skills=SkillCatalog(tmp_path / "skills"),
        competence=CompetenceRegistry(tmp_path / "competence.db"), models=_models())
    factory = AgentFactory(resolver)

    first = factory.plan(
        mission_id="mission-a", task_id="task-data", task="analise a planilha de vendas",
        tools=["read_file"], budget_usd=0.25)
    second = factory.plan(
        mission_id="mission-a", task_id="task-data", task="analise a planilha de vendas",
        tools=["read_file"], budget_usd=0.25)

    assert first == second
    assert first.specialist_id == "analista_dados"
    assert first.model == "vision-reasoning"
    assert first.budget_usd == 0.25


def test_pre_llm_hook_stays_out_of_simple_leader_turns(monkeypatch):
    class LeaderOnly:
        def resolve(self, *_args, **_kwargs):
            return {"decision": "leader", "candidates": []}

    monkeypatch.setattr(
        SpecialistResolver, "open_default", classmethod(lambda cls: LeaderOnly()))

    assert pre_llm_specialist_context(
        user_message="Responda somente: NARA_OK") is None


def test_inventory_request_does_not_bind_unrelated_traffic_or_onboarding_prompt(tmp_path):
    """A single summary word or substring must not turn marketing into stock expertise."""
    catalog = _legiao(tmp_path)
    agents = json.loads(catalog.agents_path.read_text())
    commands = json.loads(catalog.commands_path.read_text())
    agents["agents"].extend([
        {"id": "campanha_trafego", "nome": "Campanha de Tráfego Completa",
         "categoria": "Orquestradores", "especialista": "Especialista de mídia",
         "resumo": "Audita a conta, diagnostica métricas e prepara campanha de mídia.",
         "pedido": "quero subir uma campanha de tráfego"},
        {"id": "onboarding_cliente", "nome": "Onboarding de Cliente",
         "categoria": "Retenção", "resumo": "Desenha os primeiros 30 dias do cliente.",
         "pedido": "cliente novo cancela cedo"},
    ])
    commands["commands"].extend([
        {"name": "campanha_trafego", "instructions": "WRONG-TRAFFIC-PROMPT"},
        {"name": "onboarding_cliente", "instructions": "WRONG-ONBOARDING-PROMPT"},
    ])
    catalog.agents_path.write_text(json.dumps(agents))
    catalog.commands_path.write_text(json.dumps(commands))
    resolver = SpecialistResolver(
        legiao=catalog, skills=SkillCatalog(tmp_path / "skills"),
        competence=CompetenceRegistry(tmp_path / "competence.db"), models=_models())

    decision = resolver.resolve(
        "Especialista de dados: calcule os dias de cobertura de 28 unidades com saída de 7 por dia. Mostre a conta.")

    assert decision["decision"] == "leader"
    assert decision["selected"] is None
    assert {item["specialist_id"] for item in decision["candidates"]}.isdisjoint(
        {"campanha_trafego", "onboarding_cliente"})


def test_explicit_campaign_intent_still_selects_traffic_specialist(tmp_path):
    catalog = _legiao(tmp_path)
    agents = json.loads(catalog.agents_path.read_text())
    commands = json.loads(catalog.commands_path.read_text())
    agents["agents"].append({
        "id": "campanha_trafego", "nome": "Campanha de Tráfego Completa",
        "categoria": "Marketing", "resumo": "Cria criativos e mede a campanha.",
        "pedido": "quero subir uma campanha de tráfego"})
    commands["commands"].append({"name": "campanha_trafego",
                                   "instructions": "TRAFFIC-PROMPT"})
    catalog.agents_path.write_text(json.dumps(agents))
    catalog.commands_path.write_text(json.dumps(commands))
    resolver = SpecialistResolver(
        legiao=catalog, skills=SkillCatalog(tmp_path / "skills"),
        competence=CompetenceRegistry(tmp_path / "competence.db"), models=_models())

    decision = resolver.resolve("Criar campanha de tráfego completa com criativos e métricas")

    assert decision["decision"] == "specialist"
    assert decision["selected"]["specialist_id"] == "campanha_trafego"


def test_competitor_request_selects_competitor_specialist_over_shop_cro(tmp_path):
    catalog = _legiao(tmp_path)
    agents = {"agents": [
        {"id": "concorrencia", "nome": "Espião de Concorrência", "categoria": "Estratégia & Negócio",
         "resumo": "Compara concorrentes e identifica espaço no mercado.",
         "pedido": "como me diferencio num nicho lotado?"},
        {"id": "ecommerce_conversao", "nome": "Otimizador de Conversão de E-commerce",
         "categoria": "Verticais & Nichos", "resumo": "Audita checkout e ficha de produto da loja.",
         "pedido": "minha loja recebe visitas mas vende pouco"},
    ]}
    commands = {"commands": [
        {"name": "concorrencia", "instructions": "COMPARE-COMPETITORS"},
        {"name": "ecommerce_conversao", "instructions": "OPTIMIZE-CHECKOUT"},
    ]}
    catalog.agents_path.write_text(json.dumps(agents), encoding="utf-8")
    catalog.commands_path.write_text(json.dumps(commands), encoding="utf-8")
    resolver = SpecialistResolver(
        legiao=catalog, skills=SkillCatalog(tmp_path / "skills"),
        competence=CompetenceRegistry(tmp_path / "competence.db"), models=_models())

    competitor = resolver.resolve("Analise concorrentes de uma loja de móveis")
    checkout = resolver.resolve("Audite o checkout e a conversão da minha loja")

    assert competitor["selected"]["specialist_id"] == "concorrencia"
    assert checkout["selected"]["specialist_id"] == "ecommerce_conversao"


def test_long_margin_request_selects_exact_precification_title(tmp_path):
    catalog = _legiao(tmp_path)
    agents = json.loads(catalog.agents_path.read_text())
    agents["agents"][1].update({
        "nome": "Engenheiro de Precificação", "categoria": "Ofertas & Monetização",
        "resumo": "Define preço por valor percebido e ancoragem, não por custo.",
        "pedido": "acho que cobro barato demais, como precifico?"})
    agents["agents"].append({
        "id": "negociacao", "nome": "Negociador de Preço e Reunião",
        "categoria": "Vendas & Fechamento",
        "resumo": "Conduz a negociação final protegendo a margem, sem dar desconto.",
        "pedido": "fecho a venda mas dou desconto e perco margem"})
    catalog.agents_path.write_text(json.dumps(agents))
    commands = json.loads(catalog.commands_path.read_text())
    commands["commands"].append({"name": "negociacao", "instructions": "NEGOTIATION-PROMPT"})
    catalog.commands_path.write_text(json.dumps(commands))
    resolver = SpecialistResolver(
        legiao=catalog, skills=SkillCatalog(tmp_path / "skills"),
        competence=CompetenceRegistry(tmp_path / "competence.db"), models=_models())

    decision = resolver.resolve(
        "Especialista de precificação: calcule a margem bruta percentual sobre a venda "
        "e o lucro bruto total para 12 unidades. Mostre as contas.")

    assert decision["decision"] == "specialist"
    assert decision["selected"]["specialist_id"] == "precificacao"
    scores = {row["specialist_id"]: row["score"] for row in decision["candidates"]}
    assert scores["precificacao"] - scores["negociacao"] >= 0.15
