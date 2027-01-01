"""Tell Shopify to report product changes to the deployed app. Safe to run again.

    uv run python -m pipelines.register_webhooks https://your-service.run.app
    uv run python -m pipelines.register_webhooks    # only bring existing ones up to date

Run it after the first full ingest: loading the store with webhooks on would
send thousands of them. The clothes never send any (see NOT_CLOTHES).
"""

import asyncio
import sys

from backend.shopify import graphql

# Clothes are loaded in bulk and made searchable by pipelines.ingest, so Shopify doesn't
# report them: their handles start with livo- or demo- (pipelines/clothes.py).
NOT_CLOTHES = "-handle:livo* AND -handle:demo*"
TOPICS = {
    "PRODUCTS_CREATE": NOT_CLOTHES,
    "PRODUCTS_UPDATE": NOT_CLOTHES,
    "PRODUCTS_DELETE": None,  # says only the ID, and removing costs nothing
}
PATH = "/webhooks/shopify"
EXISTING = "{ webhookSubscriptions(first: 100) { nodes { id topic uri filter } } }"
CREATE = """
mutation ($topic: WebhookSubscriptionTopic!, $input: WebhookSubscriptionInput!) {
  webhookSubscriptionCreate(topic: $topic, webhookSubscription: $input) {
    userErrors { message }
  }
}
"""
UPDATE = """
mutation ($id: ID!, $input: WebhookSubscriptionInput!) {
  webhookSubscriptionUpdate(id: $id, webhookSubscription: $input) {
    userErrors { message }
  }
}
"""


async def save(mutation: str, **variables) -> None:
    [result] = (await graphql(mutation, **variables)).values()
    if result["userErrors"]:
        sys.exit(f"Shopify refused the webhook: {result['userErrors']}")


async def main(app_url: str | None = None) -> None:
    nodes = (await graphql(EXISTING))["webhookSubscriptions"]["nodes"]
    ours = [n for n in nodes if n["uri"].endswith(PATH) and n["topic"] in TOPICS]
    for node in ours:
        wanted = TOPICS[node["topic"]]
        if wanted and node["filter"] != wanted:
            await save(UPDATE, id=node["id"], input={"filter": wanted})
            print(f"{node['topic']}: clothes filtered out")
        else:
            print(f"{node['topic']}: already right")
    if not app_url:
        return
    uri = app_url.rstrip("/") + PATH
    for topic in TOPICS.keys() - {n["topic"] for n in ours if n["uri"] == uri}:
        wanted = TOPICS[topic]
        await save(CREATE, topic=topic, input={"uri": uri} | ({"filter": wanted} if wanted else {}))
        print(f"{topic}: registered")


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:2]))
