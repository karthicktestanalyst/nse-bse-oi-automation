"""Generate both print editions and the linked calculator from one snapshot."""
from pathlib import Path
import json, os, re, shutil, subprocess, sys, tempfile, zipfile
import xml.etree.ElementTree as ET
from documents import render
from hosted_excel import build_workbook


def print_book(model, guide, target):
    from nse_participant_oi_report import find_chromium_browser
    env={k:v for k,v in os.environ.items() if not k.upper().endswith(('_TOKEN','_PASSWORD','_CHAT_ID','_BOT_ID','_SECRET','_API_KEY'))}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        source=Path(tmp)/'index.html'
        html=render(model,guide)
        source.write_text(html,encoding='utf8')
        out=source.with_suffix('.pdf')
        subprocess.run([find_chromium_browser(),'--headless=new','--disable-gpu',
            '--disable-background-networking','--no-first-run','--no-pdf-header-footer',
            '--user-data-dir='+str(Path(tmp)/'profile'),'--print-to-pdf='+str(out),
            source.as_uri()],env=env,timeout=120,check=True,capture_output=True)
        pdf=out.read_bytes()
        pages=len(re.findall(rb'/Type\s*/Page\b',pdf))
        expected=21 if guide else 15
        if pages!=expected or not pdf.startswith(b'%PDF-') or b'%%EOF' not in pdf[-100:]:
            raise RuntimeError(f'PDF page check failed. Expected {expected}, found {pages}')
        shutil.copyfile(out,target)
        print(f'Validated {pages} pages in {target.name}')


def generate(model,folder):
    stamp=''.join(reversed(model['dates'][1].split('-')))
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        tmp=Path(tmp).resolve()
        snapshot=tmp/'snapshot.json'
        snapshot.write_text(json.dumps(model,ensure_ascii=False,allow_nan=False),encoding='utf8')
        primary=tmp/f'PreTrade_{stamp}_Trilingual.pdf'
        guide=tmp/f'Calculation_Guide_{stamp}_Trilingual.pdf'
        workbook=tmp/f'Participant_OI_Calculator_{stamp}.xlsx'
        print_book(model,False,primary)
        print_book(model,True,guide)
        build_workbook(snapshot,workbook,model)
        for path in [primary,guide,workbook]:
            os.replace(path,folder/path.name)
        return folder/primary.name

