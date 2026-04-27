"""diag.py"""
import sys, traceback
try:
    path = r'd:\reddit_scraper\frontend\app.py'
    with open(path, 'rb') as f:
        raw = f.read()
    content = raw.decode('utf-8').replace('\r\n', '\n')
    marker1 = '\ndef page_upload():'
    marker2 = '\n# '
    i = content.find(marker1)
    j = content.find(marker2, i + 20)
    with open('diag_out.txt', 'w') as out:
        out.write(f"i={i}\n")
        out.write(f"j={j}\n")
        out.write(f"len={len(content)}\n")
        out.write(f"around_j={repr(content[j:j+50])}\n")
        # Find the next top-level comment block after page_upload
        import re
        m = re.search(r'\n# [^\n]+Page 3', content[i:])
        if m:
            out.write(f"page3_rel={m.start()}\n")
            out.write(f"page3_abs={i + m.start()}\n")
            out.write(f"page3_text={repr(content[i+m.start():i+m.start()+40])}\n")
        else:
            out.write("page3 not found\n")
    print("OK - see diag_out.txt")
except Exception:
    with open('diag_out.txt', 'w') as out:
        traceback.print_exc(file=out)
    print("ERROR - see diag_out.txt")
