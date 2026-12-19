"""Opt-in synthetic image probe. Never sends paper text, settings, or credentials in reports."""
import argparse
import base64
import json
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import llm
import m1_parse


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Explicitly send one small request to the configured vision model')
    parser.add_argument('--output',default='test-results/vision-capability/latest.json')
    args=parser.parse_args()
    if not args.live:
        print('No model called. Use --live for one synthetic-image request.');return
    cfg=llm.vision_config()
    if not cfg.get('model') or not cfg.get('key'):raise SystemExit('Vision model is not configured.')
    expected=str(secrets.randbelow(9000)+1000)
    with m1_parse.pymupdf.open() as doc:
        p=doc.new_page(width=180,height=60);p.insert_text((15,42),expected,fontsize=36)
        png=p.get_pixmap().tobytes('png')
    options={'thinking':False} if urlparse(cfg['base']).hostname=='api.deepseek.com' else {}
    opener=llm._OPENER_SYS if llm._use_system_proxy() else llm._OPENER_DIRECT
    llm._open=lambda req,timeout:opener.open(req,timeout=timeout)
    record={'model':cfg['model'],'host':urlparse(cfg['base']).hostname,'request_count':1}
    try:
        text,usage=llm.chat([{'role':'user','content':[
            {'type':'text','text':'Read the four digits in the image. Reply only with the digits.'},
            {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(png).decode()}}]}],
            cfg=cfg,max_tokens=128,timeout=25,json_mode=False,**options)
        record.update(outcome='passed' if text.strip()==expected and usage.get('finish_reason')=='stop' else 'inconclusive',usage=usage)
    except Exception as exc:
        record.update(outcome='inconclusive',error=str(exc).replace(cfg['key'],'<redacted>')[:600])
    out=ROOT/args.output;out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(record,ensure_ascii=True))


if __name__=='__main__':main()
