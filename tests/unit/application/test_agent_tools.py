"""The tool registry and the tools' outputs (T14)."""

from onboarding.application.agent.tools import all_tools


def test_registry_finds_both_tools_with_definitions():
    tools = all_tools()
    assert set(tools) == {"search_policy", "lookup_supplier"}
    for t in tools.values():
        d = t.definition()
        assert d["name"] == t.name and d["input_schema"]["properties"]["query"]


def test_lookup_supplier_output_has_no_bank_fields():
    import inspect

    from onboarding.application.agent.tools import lookup_supplier

    source = inspect.getsource(lookup_supplier.run)
    assert "iban" not in source.lower() and "account_holder" not in source
