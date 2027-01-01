import pytest

from pipelines import register_webhooks as hooks


@pytest.fixture
def shopify(monkeypatch):
    """Keeps webhook subscriptions the way Shopify does."""
    subscriptions: list[dict] = []
    errors: list[dict] = []

    async def graphql(query, **variables):
        if "webhookSubscriptions(" in query:
            return {"webhookSubscriptions": {"nodes": [dict(s) for s in subscriptions]}}
        if errors:
            return {"webhookSubscriptionUpdate": {"userErrors": errors}}
        if "webhookSubscriptionUpdate(" in query:
            next(s for s in subscriptions if s["id"] == variables["id"]).update(variables["input"])
            return {"webhookSubscriptionUpdate": {"userErrors": []}}
        new = {"id": str(len(subscriptions)), "topic": variables["topic"], "filter": None}
        subscriptions.append(new | variables["input"])
        return {"webhookSubscriptionCreate": {"userErrors": []}}

    monkeypatch.setattr(hooks, "graphql", graphql)
    return subscriptions, errors


def old(topic: str) -> dict:
    return {"id": topic, "topic": topic, "uri": f"https://app{hooks.PATH}", "filter": None}


async def test_webhooks_registered_before_stop_reporting_clothes(shopify):
    subscriptions, _ = shopify
    subscriptions += [old(topic) for topic in hooks.TOPICS]
    subscriptions.append(old("PRODUCTS_UPDATE") | {"id": "x", "uri": "https://other/hook"})
    await hooks.main()
    assert [s["filter"] for s in subscriptions] == [
        hooks.NOT_CLOTHES,
        hooks.NOT_CLOTHES,
        None,
        None,
    ]


async def test_registering_twice_changes_nothing(shopify):
    subscriptions, _ = shopify
    await hooks.main("https://app/")
    first = [dict(s) for s in subscriptions]
    await hooks.main("https://app")
    assert subscriptions == first and {s["topic"]: s["filter"] for s in first} == hooks.TOPICS


async def test_a_refused_filter_stops_the_load(shopify):
    subscriptions, errors = shopify
    subscriptions.append(old("PRODUCTS_UPDATE"))
    errors.append({"message": "Filter is invalid"})
    with pytest.raises(SystemExit, match="Filter is invalid"):
        await hooks.main()
