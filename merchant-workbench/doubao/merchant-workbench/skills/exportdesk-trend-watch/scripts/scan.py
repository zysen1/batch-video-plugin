"""Read-only public source sampler. No login, posting or account storage."""
import argparse
import json
from radar import fetch_trends

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("market", choices=["US","GB","DE","JP"])
    parser.add_argument("query", nargs="?", default="")
    args = parser.parse_args()
    print(json.dumps(fetch_trends(args.market, args.query), ensure_ascii=False))
