# يضيف صف المتطلب DS-14 وبند السجل P-21 لتوجيه D04. يُشغَّل من جذر المستودع ضمن apply.ps1.
S = 'docs/change-requests/G1-apply/'
def rd(p): return open(p, encoding='utf-8').read()
def wr(p, t): open(p, 'w', encoding='utf-8', newline='\n').write(t)
tsv = 'docs/architecture/deep-specs/_build/requirements.tsv'
t = rd(tsv)
if 'D04.L001' not in t:
    wr(tsv, t.rstrip('\n') + '\n' + rd(S + 'requirements-row.tsv'))
led = 'docs/architecture/00-scope-accountability-ledger.md'
L = rd(led).split('\n')
if not any(l.startswith('| P-21 |') for l in L):
    k = next(i for i, l in enumerate(L) if l.startswith('| P-20 |'))
    L.insert(k + 1, rd(S + 'ledger-row.md').rstrip('\n'))
    wr(led, '\n'.join(L))
