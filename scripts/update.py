"""DART 증권신고서(지분증권)에서 공모주 청약 일정을 받아 site/schedule.json을 고칩니다."""
import collections, datetime as dt, io, json, os, re, time, urllib.parse, urllib.request, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH, MANUAL = os.path.join(ROOT, 'site/schedule.json'), os.path.join(ROOT, 'manual.json')
API = 'https://opendart.fss.or.kr/api/'
KEY = os.environ.get('DART_API_KEY', '').strip()


def call(name, **q):
    url = API + name + '.json?' + urllib.parse.urlencode({'crtfc_key': KEY, **q})
    for n in range(4):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                j = json.load(r)
            break
        except Exception as e:  # 주소에 인증키가 있으니 오류 전문은 남기지 않습니다
            if n == 3:
                raise SystemExit(f'DART 연결 실패: {name} ({type(e).__name__})') from None
            time.sleep(5 * (n + 1))
    time.sleep(0.2)
    if j.get('status') == '013':
        return {}
    if j.get('status') != '000':
        raise SystemExit(f"DART 오류 {j.get('status')}: {j.get('message')}")
    return j


def pages(**q):
    out, p = [], 1
    while True:
        j = call('list', page_no=p, page_count=100, **q)
        out += j.get('list', [])
        if p >= int(j.get('total_page') or 1):
            return out
        p += 1


def report_text(rcept):
    """공시 원문을 태그와 공백 없는 글로 받습니다. 못 받으면 빈 글을 돌려줍니다."""
    url = API + 'document.xml?' + urllib.parse.urlencode({'crtfc_key': KEY, 'rcept_no': rcept})
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            z = zipfile.ZipFile(io.BytesIO(r.read()))
        out = ''
        for n in z.namelist():
            b = z.read(n)
            try:
                t = b.decode('utf-8')
            except UnicodeDecodeError:
                t = b.decode('cp949', 'replace')
            out += re.sub(r'<[^>]*>|&[a-z#0-9]+;|\s', '', t)
        return out
    except Exception as e:  # 주소에 인증키가 있어 오류 전문은 남기지 않습니다
        print(f'원문을 받지 못함: {rcept} ({type(e).__name__})')
        return ''


def final_price(text, shares):
    """확정 (가격, 주식수)를 찾습니다. 가격 x 주식수 = 총액이 맞을 때만 믿고, 아니면 None입니다."""
    # 1) 정정표의 '모집(매출)가액(확정):8,000원-모집(매출)총액(확정):14,080,000,000원-공모주식수:1,760,000주'
    #    확정하면서 주식수가 줄기도 해서 이 묶음의 주식수를 씁니다. '9,700원~12,200원' 같은 범위는 걸리지 않습니다.
    n = r'(\d{1,3}(?:,\d{3})+)'
    found = {(num(p), num(c)) for p, t, c in re.findall(
        r'모집\(매출\)가액(?:\(확정\))?:' + n + r'원[-·]?모집\(매출\)총액(?:\(확정\))?:' + n + r'원[-·]?공모주식수:' + n + '주', text)
        if num(p) * num(c) == num(t)}
    if found:
        return found.pop() if len(found) == 1 else None
    # 2) 본문의 '확정공모가액 8,000원'
    votes = collections.Counter()
    for gap, v in re.findall(r'확정공모가(?:액|격)?([^\d]{0,40})' + n + '원', text):
        p = num(v)
        if not re.search('희망|밴드|예정', gap) and shares and f'{p * shares:,}' in text:
            votes[p] += 1
    top = votes.most_common(2)
    return (top[0][0], shares) if top and (len(top) == 1 or top[0][1] > top[1][1]) else None


def num(v):
    s = re.sub(r'[^\d]', '', str(v or '').split('.')[0])
    return int(s) if s else None


def dates(v):
    """'2027년 01월 13일 ~ 2027년 01월 14일', '2027.01.13 ~ 01.14' 등을 읽습니다."""
    out, y = [], None
    for a, m, d in re.findall(r'(?:(\d{4})\s*[년.\-/]\s*)?(\d{1,2})\s*[월.\-/]\s*(\d{1,2})', str(v or '')):
        y = int(a) if a else y
        try:
            out.append(dt.date(y, int(m), int(d)).isoformat())
        except (TypeError, ValueError):
            pass
    return out


ALIAS = {'엔에이치': 'NH', '케이비': 'KB', '아이비케이': 'IBK', '비엔케이': 'BNK', '디비': 'DB', '에스케이': 'SK',
         '아이엠': 'iM', '엘에스': 'LS', '유진증권': '유진투자증권'}


def broker(s):
    s = re.sub(r'주식회사|\(주\)|㈜|\s', '', s or '')
    for a, b in ALIAS.items():
        if s.startswith(a):
            s = b + s[len(a):]
    return s


def norm(s):
    return re.sub(r'주식회사|\(주\)|㈜|\s', '', s or '').replace('기업인수목적', '스팩').lower()


def parse(j):
    g = {x.get('title', '').replace(' ', ''): x.get('list', []) for x in j.get('group', [])}
    top = max((r['rcept_no'] for r in g.get('일반사항', [])), default=None)
    if not top:
        return None
    pick = lambda t: [r for r in g.get(t, []) if r.get('rcept_no') == top]
    gen, sec, und = pick('일반사항')[0], pick('증권의종류'), pick('인수인정보')
    sub, pay = dates(gen.get('sbd')), dates(gen.get('pymd'))
    if not sub or not und or not any('공모' in (r.get('slmthn') or '') for r in sec):
        return None
    o = {'rcept': top, 'sub1': sub[0], 'sub2': sub[-1], 'refund': pay[-1] if pay else None,
         'brokers': list(dict.fromkeys(broker(r.get('actnmn')) for r in und if broker(r.get('actnmn')) not in ('', '-'))),
         'shares': sum(num(r.get('udtcnt')) or 0 for r in und) or sum(num(r.get('stkcnt')) or 0 for r in sec) or None,
         '_price': next((num(r.get('slprc')) for r in sec if num(r.get('slprc'))), None)}
    return o if o['sub1'] <= o['sub2'] and o['brokers'] else None


ASK = '공모가가 확정됐어요. 확정가는 DART 공시에서 확인하세요.'


def merge(old, new, final):
    it, p = dict(old), new.pop('_price')
    moved = old.get('sub1') and old['sub1'] != new['sub1']
    if moved:
        a, b = (dt.date.fromisoformat(old[k]) for k in ('sub1', 'sub2'))
        it['note'] = f'{a.month}.{a.day}~{b.month}.{b.day} 청약에서 바뀌었어요.'
        for k in ('listing', 'listingEst', 'forecast', 'comp', 'price', 'priceFrom', 'finalShares'):
            it.pop(k, None)
    it.update({k: v for k, v in new.items() if v})
    if p and '스팩' in norm(it['name']):
        it['price'] = p
        return it
    if p and it.get('low') != p:  # 요약값은 확정 뒤에도 희망 공모가 하단입니다
        it['low'] = p
        it.pop('high', None)
    if it.get('note') == ASK:
        it.pop('note')
    if not final:
        it.pop('price', None)
        it.pop('priceFrom', None)
        it.pop('finalShares', None)
    elif it.get('priceFrom') != final:
        it.pop('price', None)
        text = report_text(final)
        hit = final_price(text, it.get('shares'))
        if not hit:  # 원인을 볼 수 있게 가격 주변 문장을 남깁니다
            print(f"[원문] {it['name']} {final} 글자수 {len(text)} 주식수 {it.get('shares')}")
            for m in list(re.finditer(r'확정공모가|확정가|모집\(매출\)가액|모집\(매출\)총액|발행가액', text))[:14]:
                print('   ', text[max(0, m.start() - 40):m.end() + 130])
        if hit:
            it.update(price=hit[0], finalShares=hit[1], priceFrom=final)
        else:
            it.setdefault('note', ASK)
    if it.get('priceFrom') and it.get('finalShares'):
        it['shares'] = it['finalShares']  # 요약값은 줄기 전 주식수입니다
    print(f"{it['name']}: " + (f"확정 {it['price']:,}원 {it.get('shares') or 0:,}주" if it.get('price') else '확정가 못 찾음' if final else '확정 전'))
    return it


def main():
    if not KEY:
        print('DART_API_KEY가 없어 일정 업데이트를 건너뜁니다.')
        return
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date()
    ymd = lambda n: (today - dt.timedelta(days=n)).strftime('%Y%m%d')
    with open(PATH, encoding='utf-8') as f:
        data = json.load(f)
    items = {i['id']: i for i in data['items']}
    by_corp = {i['corp']: i['id'] for i in items.values() if i.get('corp')}
    by_name = {norm(i['name']): i['id'] for i in items.values()}
    corps = {}
    for r in pages(bgn_de=ymd(85), end_de=ymd(0), pblntf_ty='C', pblntf_detail_ty='C001'):
        # 상장 전 회사는 '기타(E)'로 분류됩니다. 상장사의 유상증자는 뺍니다.
        if r['corp_cls'] == 'E' or r['corp_code'] in by_corp or norm(r['corp_name']) in by_name:
            corps[r['corp_code']] = r['corp_name']
    n = 0
    for code, name in corps.items():
        new = parse(call('estkRs', corp_code=code, bgn_de=ymd(330), end_de=ymd(0)))
        if not new or new['sub2'] < (today - dt.timedelta(days=120)).isoformat():
            continue
        id_ = by_corp.get(code) or by_name.get(norm(name)) or 'd' + code
        reps = sorted(pages(corp_code=code, bgn_de=ymd(330), end_de=ymd(0), pblntf_ty='C'), key=lambda r: r['rcept_no'])
        final = next((r['rcept_no'] for r in reversed(reps) if '발행조건확정' in r['report_nm'] and '증권신고서' in r['report_nm']), None)
        it = merge(items.get(id_, {'id': id_, 'name': re.sub(r'\s*(주식회사|\(주\)|㈜)\s*', '', name).replace('기업인수목적', '스팩')}), new, final)
        it['corp'] = code
        if reps and '철회' in reps[-1]['report_nm']:
            it['hidden'] = True
        else:
            it.pop('hidden', None)
        items[id_] = it
        n += 1
    if corps and not n:
        raise SystemExit('받은 신고서를 하나도 읽지 못했어요. 응답 형식을 확인하세요. 기존 일정은 그대로 둡니다.')
    with open(MANUAL, encoding='utf-8') as f:
        for name, v in json.load(f).items():
            for it in items.values():
                if it['name'] == name:
                    it.update(v)
    data = {'checked': today.isoformat(), 'items': sorted(items.values(), key=lambda i: i['sub1'], reverse=True)}
    with open(PATH, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(f'{n}개 종목 확인')


if __name__ == '__main__':
    main()
