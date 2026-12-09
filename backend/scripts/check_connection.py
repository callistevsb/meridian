"""Check the Alpaca paper connection: python -m backend.scripts.check_connection

Prints account status and balances. Never prints keys.
"""

from backend.data.alpaca_client import MissingKeysError, trading_client


def main() -> int:
    try:
        account = trading_client().get_account()
    except MissingKeysError as e:
        print(e)
        return 1

    print("Connected to Alpaca PAPER account")
    print(f"  status:        {account.status}")
    print(f"  equity:        ${float(account.equity):,.2f}")
    print(f"  cash:          ${float(account.cash):,.2f}")
    print(f"  buying power:  ${float(account.buying_power):,.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
