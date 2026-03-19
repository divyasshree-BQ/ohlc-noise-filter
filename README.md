# OHLC Noise Filter

Trade filters and OHLC aggregation using the [Bitquery Price Index Algorithm](https://docs.bitquery.io/docs/blockchain/Price-Index-Algorithm/).

## Setup

1. Clone the repo and install dependencies:

   ```bash
   pip install requests python-dotenv
   ```

2. Create a `.env` file with your Bitquery API token:

   ```
   OAUTH_TOKEN=your_bitquery_oauth_token
   ```

## Usage

- **`filter.py`** — Filter logic and OHLC computation from trade data (min amount rules, decimals, etc.).
- **`fetch.py`** — Fetches latest Solana DEX trades from Bitquery and runs them through the filter.

Run the fetcher:

```bash
python fetch.py
```

## License

MIT
