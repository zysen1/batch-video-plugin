"""One row of comparable, aggregated acquisition data. No network access."""
from argparse import ArgumentParser, ArgumentTypeError
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json

def amount(value):
    try:
        n = Decimal(value)
        if n.is_finite() and 0 <= n <= 10**15:
            return n
    except InvalidOperation:
        pass
    raise ArgumentTypeError('请输入非负有限数值')

def count(value):
    n = amount(value)
    if n != n.to_integral_value():
        raise ArgumentTypeError('请输入整数')
    return n

def ratio(num, denom, scale=1):
    if num is None or not denom:
        return None
    return str((num * scale / denom).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

def metrics(visits=None, orders=None, leads=None, spend=None, revenue=None, new_customers=None):
    return {
        'order_cvr_pct': ratio(orders, visits, 100),
        'cost_per_lead': ratio(spend, leads),
        'cost_per_order': ratio(spend, orders),
        'cost_per_new_customer': ratio(spend, new_customers),
        'roas': ratio(revenue, spend),
    }

if __name__ == '__main__':
    ap = ArgumentParser(description=__doc__)
    for field in ['visits', 'orders', 'leads', 'new-customers', 'spend', 'revenue']:
        ap.add_argument('--'+field, type=amount if field in ('spend', 'revenue') else count)
    print(json.dumps(metrics(**vars(ap.parse_args())), indent=2))
