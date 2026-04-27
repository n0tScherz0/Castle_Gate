"""diag2.py"""
import sys, traceback, re
try:
    path = r'd:\reddit_scraper\frontend\app.py'
    with open(path, 'rb') as f:
        raw = f.read()
    content = raw.decode('utf-8').replace('\r\n', '\n')
    marker1 = '\ndef page_upload():'
    i = content.find(marker1)
    # Find the next section comment after page_upload
    m = re.search(r'\n# [^\n]*Page 3', content[i:])
    page3_abs = (i + m.start()) if m else -1
    with open('diag_out.txt', 'w', encoding='utf-8') as out:
        out.write(f"i={i}\n")
        out.write(f"page3_abs={page3_abs}\n")
        if page3_abs > 0:
            out.write(f"page3_text={repr(content[page3_abs:page3_abs+60])}\n")
    print("OK")
except Exception:
    with open('diag_out.txt', 'w', encoding='utf-8') as out:
        traceback.print_exc(file=out)
    print("ERROR")
