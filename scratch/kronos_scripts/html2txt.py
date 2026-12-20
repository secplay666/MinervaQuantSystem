import sys, re, html
from html.parser import HTMLParser
class P(HTMLParser):
    def __init__(s):
        super().__init__(); s.out=[]; s.skip=0
    def handle_starttag(s,t,a):
        if t in('script','style','math'): s.skip+=1
        if t in('p','div','tr','h1','h2','h3','h4','li','br','table','figcaption'): s.out.append('\n')
        if t in('td','th'): s.out.append(' | ')
        if t=='math':
            for k,v in a:
                if k=='alttext': s.out.append(' '+v+' ')
    def handle_endtag(s,t):
        if t in('script','style','math'): s.skip-=1
    def handle_data(s,d):
        if not s.skip: s.out.append(d)
p=P(); p.feed(open(sys.argv[1],encoding='utf-8',errors='replace').read())
t=''.join(p.out); t=re.sub(r'[ \t]+',' ',t); t=re.sub(r'\n\s*\n+','\n',t)
open(sys.argv[2],'w',encoding='utf-8').write(t)
