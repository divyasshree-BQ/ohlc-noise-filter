import requests
import json
import os
from filter import apply_to_fetch_response
from dotenv import load_dotenv
load_dotenv()

url = "https://streaming.bitquery.io/graphql"

LATEST_TRADES_QUERY = """
query LatestTrades {
  Solana {
    DEXTradeByTokens(
      orderBy: {descending: Block_Time}
      limit: {count: 10000}
      where: {Trade: {Currency: {MintAddress: {is: "6p6xgHyF7AeE6TZkSmFsko444wqoP15icUSqi2jfGiPN"}}, Side: {Currency: {MintAddress: {in: ["", "So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB", "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm"]}}}}}
    ) {
      Block {
        Time
      }
      Transaction {
        Signature
      }
      Trade {
        Market {
          MarketAddress
        }
        Dex {
          ProtocolName
          ProtocolFamily
        }
        AmountInUSD
        PriceInUSD
        Amount
        Currency {
          Name
        }
        Side {
          Type
          Currency {
            Symbol
            MintAddress
            Name
          }
          AmountInUSD
          Amount
        }
      }
    }
  }
}
"""

payload = json.dumps({
    "query": LATEST_TRADES_QUERY.strip(),
})
headers = {
    "Content-Type": "application/json",
    "Authorization": "Bearer " + os.getenv("OAUTH_TOKEN"),
}

response = requests.request("POST", url, headers=headers, data=payload)

data = response.json()
filtered = apply_to_fetch_response(data)
