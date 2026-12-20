"""Call the MCP tools directly, without the LLM."""

from navigator import safety, server


def test_list_schemes_in_marathi():
    out = server.list_schemes(lang="mr")
    assert out["ok"] and any("लाडकी बहीण" in s["name"] for s in out["schemes"])


def test_check_eligibility_tool():
    out = server.check_eligibility(lang="hi", age=52, owns_farmland=True,
                                   family_income_tax_payer=False, family_govt_employee=False)
    assert out["ok"]
    by_id = {r["scheme_id"]: r for r in out["results"]}
    assert by_id["pm_kisan"]["status"] == "eligible"
    assert by_id["pm_kisan"]["source_url"].startswith("https://")


def test_check_eligibility_rejects_bad_age():
    out = server.check_eligibility(age=500)
    assert out["ok"] is False and "Age" in out["error"]


def test_state_is_normalised():
    out = server.check_eligibility(gender="female", state=" Maharashtra ", age=30, family_income_annual=1,
                                   family_income_tax_payer=False, family_govt_employee=False,
                                   family_owns_four_wheeler=False)
    assert "ladki_bahin" in {r["scheme_id"] for r in out["results"] if r["status"] == "eligible"}


def test_queue_tool_only_queues():
    out = server.queue_reply_for_approval(to="Sunita", text="नमस्ते")
    assert out["status"] == "waiting_for_volunteer_approval"
    assert safety.ApprovalQueue().get(out["queued_id"])["status"] == "pending"


def test_there_is_no_send_tool():
    import asyncio
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"list_schemes", "check_eligibility", "queue_reply_for_approval"}
