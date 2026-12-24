"""Tell Shopify to report product changes to the deployed app. Safe to run again.

    uv run python -m pipelines.register_webhooks https://your-service.run.app

Run it after the first full ingest: loading the store with webhooks on would
send thousands of them.
"""

import asyncio
import sys

from backend.shopify import graphql

TOPICS = ("PRODUCTS_CREATE", "PRODUCTS_UPDATE", "PRODUCTS_DELETE")
EXISTING = "{ webhookSubscriptions(first: 100) { nodes { topic uri } } }"
CREATE = """
mutation ($topic: WebhookSubscriptionTopic!, $uri: String!) {
  webhookSubscriptionCreate(topic: $topic, webhookSubscription: { uri: $uri }) {
    userErrors { message }
  }
}
"""


async def main(app_url: str) -> None:
    uri = f"{app_url.rstrip('/')}/webhooks/shopify"
    nodes = (await graphql(EXISTING))["webhookSubscriptions"]["nodes"]
    existing = {n["topic"] for n in nodes if n["uri"] == uri}
    for topic in TOPICS:
        if topic in existing:
            print(f"{topic}: already registered")
            continue
        result = await graphql(CREATE, topic=topic, uri=uri)
        print(f"{topic}: {result['webhookSubscriptionCreate']['userErrors'] or 'registered'}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
