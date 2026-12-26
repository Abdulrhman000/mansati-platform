# -*- coding: utf-8 -*-
"""Build deep-specs from source/ + _build/requirements.tsv and prove coverage.

Usage (from repo root):  python docs/architecture/deep-specs/_build/build.py [--check]
--check: verify only (non-zero exit on any uncovered anchor / unknown ledger id / bad range).
"""
import re, sys, json, os, collections

HERE = os.path.dirname(os.path.abspath(__file__))
DS_DIR = os.path.dirname(HERE)
SRC = os.path.join(DS_DIR, 'source')
ARCH = os.path.dirname(DS_DIR)
LEDGER = os.path.join(ARCH, '00-scope-accountability-ledger.md')
TSV = os.path.join(HERE, 'requirements.tsv')

DS_TITLES = collections.OrderedDict([
    ('DS-01', ('identity-principles', 'الهوية والمبادئ الحاكمة ودستور سرعة العائد')),
    ('DS-02', ('org-consciousness', 'الركيزة 1: الوعي المؤسسي (الهيكل، الاختصاصات، RACI، الذاكرة المؤسسية)')),
    ('DS-03', ('consultant-core-agent-factory', 'الركيزة 2: العقل الاستشاري ومصنع الوكلاء وعقول الوكلاء ومهاراتهم')),
    ('DS-04', ('zero-bureaucracy', 'الركيزة 3: محرك تصفير البيروقراطية وإعادة الهندسة وذكاء العمليات')),
    ('DS-05', ('arabic-humanization-reports', 'الركيزة 4: العربية الأصيلة والأنسنة التكيفية والتقارير المميزة')),
    ('DS-06', ('framework-packs', 'حزم الأطر: التميز المؤسسي والجوائز والأيزو')),
    ('DS-07', ('measurement-roi-evidence', 'القياس والعائد والأدلة')),
    ('DS-08', ('cockpit-ui', 'غرفة القيادة والواجهات 2D/3D')),
    ('DS-09', ('governance-maturity', 'الحوكمة وبوابة النضج والترقية والبحث والتطوير')),
    ('DS-10', ('technical-kernel', 'النواة التقنية والمحركات والموصلات')),
    ('DS-11', ('cyber-compliance', 'الأمن السيبراني والامتثال السيادي')),
    ('DS-12', ('commercial-marketplace', 'الركيزة 5: التجاري، AWS Marketplace، الترخيص، الباقات')),
    ('DS-13', ('front-office', 'المكتب الأمامي والقنوات (V1.4 معزول في DMZ)')),
    ('DS-14', ('delivery-governance', 'التسليم وحوكمة المستودع')),
])
PILLARS = {'P0': 'النواة', 'P1': 'الوعي المؤسسي', 'P2': 'العقل الاستشاري ومصنع الوكلاء', 'P3': 'تصفير البيروقراطية',
           'P4': 'العربية والتقارير', 'P5': 'التجاري', 'PG': 'الحوكمة والنضج', 'PF': 'المكتب الأمامي',
           'PS': 'الأمن', 'PD': 'التسليم'}
VERSIONS = ['V1.0', 'V1.1', 'V1.2', 'V1.3', 'V1.4', 'V2.0', 'منجز']
COMPONENTS = {f'C{i}' for i in range(0, 39)} | {'ALL', '—'}

def norm(s):
    return re.sub(r'[\s\*\|`>#\-]+', ' ', s).strip()

def load_sources():
    msgs = collections.OrderedDict()
    for fn in sorted(os.listdir(SRC)):
        if not fn.endswith('.md'):
            continue
        mid = fn[:-3]
        txt = open(os.path.join(SRC, fn), encoding='utf-8').read()
        title = txt.split('\n', 1)[0].lstrip('# ').strip()
        lines = collections.OrderedDict()
        for l in txt.split('\n'):
            m = re.match(r'^`(%s\.L\d{3})` (.*)$' % re.escape(mid), l)
            if m:
                lines[m.group(1)] = m.group(2)
        msgs[mid] = {'title': title, 'lines': lines, 'file': fn}
    # message order: M01..M63 then D*
    order = sorted([k for k in msgs if k.startswith('M')]) + sorted([k for k in msgs if not k.startswith('M')])
    msgs = collections.OrderedDict((k, msgs[k]) for k in order)
    seen, dups = {}, {}
    for mid, m in msgs.items():
        if not mid.startswith('M'):
            continue
        for aid, t in m['lines'].items():
            n = norm(t)
            if len(n) > 25 and n in seen:
                dups[aid] = seen[n]
            elif len(n) > 25:
                seen[n] = aid
    return msgs, dups

def auto_excl(text):
    s = text.strip()
    if re.fullmatch(r'[-*_.\s]+', s):
        return 'فاصل'
    if s.startswith('!['):
        return 'صورة'
    return None

def expand(anchor, msgs):
    m = re.fullmatch(r'([A-Z]\d{2})\.L(\d{3})(?:-L(\d{3}))?', anchor)
    if not m:
        raise ValueError('bad anchor ' + anchor)
    mid, a = m.group(1), int(m.group(2))
    b = int(m.group(3) or a)
    if mid not in msgs or b < a:
        raise ValueError('bad anchor ' + anchor)
    out = []
    for k in range(a, b + 1):
        aid = f'{mid}.L{k:03d}'
        if aid not in msgs[mid]['lines']:
            raise ValueError('anchor beyond message end: ' + aid)
        out.append(aid)
    return out

def load_ledger():
    """بند السجل ← (الاسم، خانة الإصدار). الخانة الرابعة هي الإصدار في كل جداول §5، والحالة في §5.12."""
    if not os.path.exists(LEDGER):
        return {}
    out = collections.OrderedDict()
    for line in open(LEDGER, encoding='utf-8'):
        c = [x.strip() for x in line.split('|')]
        if len(c) > 5 and re.fullmatch(r'[A-Z]-\d{2}', c[1]):
            out[c[1]] = (c[2], c[4])
    return out

def versions(cell):
    """الإصدارات السارية في خانة، بلا القيم السابقة المحفوظة في `_(...؛ كان: ...)_`."""
    return set(re.findall(r'V\d\.\d', re.sub(r'_\(.*?\)_', '', cell)))

def release_errors(reqs, ledger):
    """موعد واحد لكل بند (T-404): إصدار المتطلب يطابق أحد بنوده، أو يحمل البند «موعد معلق: Q-…»."""
    errors = []
    for r in reqs:
        cells = [ledger[x][1] for x in r['ledger'] if x in ledger]
        dated = [c for c in cells if versions(c)]
        if r['ver'] == 'منجز' or not dated or any('موعد معلق: Q-' in c for c in cells):
            continue
        if not any(r['ver'] in versions(c) for c in dated):
            errors.append(f'{r["id"]}: الإصدار {r["ver"]} لا يطابق السجل في {"، ".join(r["ledger"])}')
    return errors

def load_reqs(msgs):
    reqs, errors = [], []
    counters = collections.Counter()
    for i, raw in enumerate(open(TSV, encoding='utf-8').read().split('\n'), 1):
        if not raw.strip() or raw.startswith('#'):
            continue
        c = raw.split('\t')
        if len(c) != 8:
            errors.append(f'TSV line {i}: expected 8 columns, got {len(c)}')
            continue
        ds, ver, pil, led, comp, anc, title, spec = [x.strip() for x in c]
        if ds not in DS_TITLES: errors.append(f'TSV line {i}: unknown DS {ds}')
        if ver not in VERSIONS: errors.append(f'TSV line {i}: unknown version {ver}')
        for p in pil.split(';'):
            if p not in PILLARS: errors.append(f'TSV line {i}: unknown pillar {p}')
        comps = [x for x in comp.split(';') if x]
        for x in comps:
            if x not in COMPONENTS: errors.append(f'TSV line {i}: unknown component {x}')
        anchors = []
        for a in anc.split(';'):
            try:
                anchors += expand(a.strip(), msgs)
            except ValueError as e:
                errors.append(f'TSV line {i}: {e}')
        counters[ds] += 1
        reqs.append(dict(id=f'{ds}.R{counters[ds]:03d}', ds=ds, ver=ver, pillars=pil.split(';'),
                         ledger=[x for x in led.split(';') if x and x != '—'], comps=comps,
                         ranges=anc.split(';'), anchors=anchors, title=title, spec=spec))
    return reqs, errors

def src_link(rng, depth):
    mid = rng.split('.')[0]
    return f'[`{rng}`]({depth}source/{mid}.md)'

def render_ds(ds, reqs, msgs, dups):
    slug, title = DS_TITLES[ds]
    mine = [r for r in reqs if r['ds'] == ds]
    vc = collections.Counter(r['ver'] for r in mine)
    out = [f'# {ds} — {title}', '',
           '> ملف مُولَّد بالسكربت `_build/build.py` من `_build/requirements.tsv` و `source/`. **لا تعدله يدوياً**؛ عدّل الجدول ثم أعد التوليد.',
           '> كل متطلب يحمل معرفاً ثابتاً `' + ds + '.Rnnn` يُستشهد به في سجل المساءلة ومواصفات المكونات وأوصاف الـ PR.',
           '> النص الخام لكل متطلب مُدرج حرفياً داخل "النص المصدر"؛ عند أي التباس يحكم النص الخام ثم قرار المالك D01.', '',
           '**توزيع الإصدارات:** ' + '، '.join(f'{v}: {vc[v]}' for v in VERSIONS if vc[v]) + f' — **المجموع:** {len(mine)}', '',
           '## الفهرس', '']
    for r in mine:
        out.append(f'- [{r["id"]}](#{r["id"].lower().replace(".", "")}) — {r["title"]} `{r["ver"]}`')
    out.append('')
    for r in mine:
        out += [f'## {r["id"]}', '', f'### {r["title"]}', '',
                '| الحقل | القيمة |', '|---|---|',
                f'| الإصدار | `{r["ver"]}` |',
                f'| الركيزة | {"، ".join(p + " " + PILLARS[p] for p in r["pillars"])} |',
                f'| بنود السجل | {"، ".join("`" + x + "`" for x in r["ledger"]) or "—"} |',
                f'| المكونات | {"، ".join("`" + x + "`" for x in r["comps"]) or "—"} |',
                f'| المصدر | {"، ".join(src_link(x, "") for x in r["ranges"])} |', '',
                '**المواصفة:**', '', r['spec'], '',
                '<details><summary>النص المصدر حرفياً (' + str(len(r['anchors'])) + ' سطراً)</summary>', '']
        for a in r['anchors']:
            mid = a.split('.')[0]
            t = msgs[mid]['lines'][a]
            note = f' _(مكرر حرفياً من `{dups[a]}`)_' if a in dups else ''
            out.append(f'- `{a}`{note} {t}')
        out += ['', '</details>', '']
    return '\n'.join(out) + '\n', len(mine)

def main():
    check_only = '--check' in sys.argv
    msgs, dups = load_sources()
    reqs, errors = load_reqs(msgs)
    ledger = load_ledger()
    known = set(ledger)
    if known:
        for r in reqs:
            for x in r['ledger']:
                if x not in known:
                    errors.append(f'{r["id"]}: unknown ledger id {x}')
    errors += release_errors(reqs, ledger)
    cover = collections.defaultdict(list)
    for r in reqs:
        for a in r['anchors']:
            cover[a].append(r['id'])
    status, uncovered = {}, []
    for mid, m in msgs.items():
        for a, t in m['lines'].items():
            if a in cover:
                status[a] = ('REQ', cover[a])
            elif auto_excl(t):
                status[a] = ('EXCL', auto_excl(t))
            elif a in dups and dups[a] in cover:
                status[a] = ('DUP', dups[a])
            else:
                status[a] = ('NONE', None)
                uncovered.append(a)
    errors += [f'uncovered anchor {a}' for a in uncovered]
    total = sum(len(m['lines']) for m in msgs.values())
    print(f'sources={len(msgs)} lines={total} reqs={len(reqs)} errors={len(errors)}')
    for e in errors[:80]:
        print('  ' + e)
    if check_only:
        sys.exit(1 if errors else 0)

    # DS files
    counts = {}
    for ds, (slug, _) in DS_TITLES.items():
        txt, n = render_ds(ds, reqs, msgs, dups)
        counts[ds] = n
        open(os.path.join(DS_DIR, f'{ds}-{slug}.md'), 'w', encoding='utf-8', newline='\n').write(txt)

    req_file = {r['id']: f'{r["ds"]}-{DS_TITLES[r["ds"]][0]}.md#{r["id"].lower().replace(".", "")}' for r in reqs}

    # coverage
    cov = ['# 99 — إثبات التغطية الشاملة', '',
           '> مُولَّد بالسكربت. كل سطر غير فارغ في الرسائل 1–63 (وتوجيه المالك D01) يحمل مرساة، وكل مرساة يجب أن تكون: '
           '**REQ** (مغطاة بمتطلب DS واحد على الأقل)، أو **DUP** (تكرار حرفي لسطر سابق مغطى)، أو **EXCL** (فاصل/صورة بلا محتوى). '
           'أي مرساة خارج ذلك تُفشل الفحص `build.py --check` في CI.', '',
           '| الرسالة | العنوان | الأسطر | REQ | DUP | EXCL | غير مغطاة | متطلبات مرتبطة |', '|---|---|---|---|---|---|---|---|']
    tot = collections.Counter()
    for mid, m in msgs.items():
        c = collections.Counter(status[a][0] for a in m['lines'])
        rq = sorted({x for a in m['lines'] if status[a][0] == 'REQ' for x in status[a][1]})
        tot.update(c); tot['lines'] += len(m['lines'])
        cov.append(f'| [{mid}](source/{m["file"]}) | {m["title"][:70]} | {len(m["lines"])} | {c["REQ"]} | {c["DUP"]} | {c["EXCL"]} | {c["NONE"]} | {len(rq)} |')
    cov.append(f'| **المجموع** | | **{tot["lines"]}** | **{tot["REQ"]}** | **{tot["DUP"]}** | **{tot["EXCL"]}** | **{tot["NONE"]}** | **{len(reqs)}** |')
    pct = 100.0 * (tot['lines'] - tot['NONE']) / max(tot['lines'], 1)
    vc = collections.Counter(r['ver'] for r in reqs)
    cov += ['', f'**نسبة التغطية المحسوبة:** {pct:.1f}% ({tot["lines"] - tot["NONE"]} من {tot["lines"]} سطراً).', '',
            '## توزيع المتطلبات على الإصدارات', '', '| الإصدار | عدد المتطلبات |', '|---|---|']
    cov += [f'| {v} | {vc[v]} |' for v in VERSIONS if vc[v]]
    cov += ['', '## توزيع المتطلبات على ملفات DS', '', '| الملف | العنوان | المتطلبات |', '|---|---|---|']
    cov += [f'| [{ds}]({ds}-{DS_TITLES[ds][0]}.md) | {DS_TITLES[ds][1]} | {counts[ds]} |' for ds in DS_TITLES]
    conflict = [r for r in reqs if r['ds'] == 'DS-13' or 'تعارض سيبراني' in r['spec']]
    cov += ['', '## البنود المحسومة بقيد سيبراني (منقولة كاملة ومعلَّمة، غير محذوفة)', '',
            'وفق D01.L032 يُستثنى فقط ما تعارض صراحةً مع الحوكمة السيبرانية وحُسم بقيد معماري. هذه البنود **لم تُحذف**: '
            'نُقل نصها كاملاً، ووُضعت في V1.4 خلف محيط DMZ معزول، مع حجز منافذها في V1.0.', '']
    cov += [f'- [{r["id"]}]({req_file[r["id"]]}) {r["title"]} `{r["ver"]}`' for r in conflict]
    excl = [(a, status[a][1]) for a in status if status[a][0] == 'EXCL']
    cov += ['', f'## الأسطر المستبعدة آلياً ({len(excl)})', '', 'فواصل `---` ونقاط مفردة وصور؛ لا تحمل محتوى.', '',
            ' '.join(f'`{a}`' for a, _ in excl), '',
            f'## الأسطر المكررة حرفياً ({tot["DUP"]})', '',
            'سطر طوله المطبّع أكبر من 25 حرفاً ومطابق حرفياً لسطر سابق (غالباً تكرار Prompt 0 بين الرسائل). يرث تغطية أصله.', '', '| المرساة | الأصل |', '|---|---|']
    cov += [f'| `{a}` | `{status[a][1]}` |' for a in status if status[a][0] == 'DUP']
    open(os.path.join(DS_DIR, '99-coverage.md'), 'w', encoding='utf-8', newline='\n').write('\n'.join(cov) + '\n')

    # traceability
    by_led, by_comp = collections.defaultdict(list), collections.defaultdict(list)
    for r in reqs:
        for x in r['ledger']: by_led[x].append(r['id'])
        for x in r['comps']: by_comp[x].append(r['id'])
    def k(x):
        m = re.match(r'([A-Z]+)-?(\d+)', x)
        return (m.group(1), int(m.group(2))) if m else (x, 0)
    tr = ['# 98 — مصفوفة التتبع: السجل والمكونات ← المتطلبات العميقة', '',
          '> مُولَّد بالسكربت. يُستخدم لربط كل بند في `00-scope-accountability-ledger.md` وكل مكون في `02-component-specs.md` بفقراته الدقيقة.', '',
          '## بنود السجل ← المتطلبات', '', '| بند السجل | المتطلبات |', '|---|---|']
    tr += [f'| `{x}` | ' + '، '.join(f'[{i}]({req_file[i]})' for i in by_led[x]) + ' |' for x in sorted(by_led, key=k)]
    missing = sorted(known - set(by_led), key=k) if known else []
    tr += ['', f'**بنود سجل بلا متطلب عميق مباشر:** {len(missing)}' + (' — ' + '، '.join(f'`{x}`' for x in missing) if missing else ''), '',
           '## المكونات ← المتطلبات', '', '| المكون | المتطلبات |', '|---|---|']
    tr += [f'| `{x}` | ' + '، '.join(f'[{i}]({req_file[i]})' for i in by_comp[x]) + ' |' for x in sorted(by_comp, key=k)]
    open(os.path.join(DS_DIR, '98-traceability.md'), 'w', encoding='utf-8', newline='\n').write('\n'.join(tr) + '\n')
    json.dump({'ledger': by_led, 'components': by_comp, 'files': req_file, 'missing_ledger': missing,
               'totals': {'lines': tot['lines'], 'REQ': tot['REQ'], 'DUP': tot['DUP'], 'EXCL': tot['EXCL'], 'NONE': tot['NONE'], 'reqs': len(reqs)},
               'versions': vc, 'per_ds': counts},
              open(os.path.join(HERE, 'links.json'), 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)
    print('built', len(reqs), 'requirements;', f'coverage {pct:.1f}%', 'missing ledger:', len(missing))
    sys.exit(1 if errors else 0)

if __name__ == '__main__':
    main()
