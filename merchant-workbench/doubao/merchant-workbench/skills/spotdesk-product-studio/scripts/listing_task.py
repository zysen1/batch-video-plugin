"""Run the text-only product listing flow without installing a media encoder."""
import argparse
import json
from pathlib import Path
if __package__:
    from . import market_pack, playbooks
else:
    import market_pack, playbooks

def main(argv=None):
    cli=argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument('--input',required=True,type=Path)
    cli.add_argument('--out',required=True,type=Path)
    args=cli.parse_args(argv)
    path=args.input.expanduser()
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=65536:
        raise ValueError('请提供不超过 64 KB 的本地商品文案 JSON。')
    data=json.loads(path.read_text(encoding='utf-8-sig'),object_pairs_hook=playbooks.unique_fields)
    if not isinstance(data,dict) or not isinstance(data.get('market'),str) or data['market'] not in ('US','GB','DE','JP'):
        raise ValueError('请核对文案目标市场。')
    name=data.get('product')
    if not isinstance(name,str) or not name.strip() or not name.isprintable() or len(name)>160:
        raise ValueError('请填写商品名称。')
    listing=market_pack.normalize_listing(data.get('listing'))
    if not listing.get('title') or not any(listing.get(k) for k in ('description','bullets')):
        raise ValueError('请根据商品资料填写文案标题和详情或要点。')
    out=args.out.expanduser()
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    info=dict(product=name,market=data['market'],clips={})
    info.update(market_pack.write(out,dict(name=name),info,dict(listing=listing),data['market']))
    (out/'report.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
    print(out/'上架与发布.html')
    return 0
