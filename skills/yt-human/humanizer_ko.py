#!/usr/bin/env python3
"""humanizer_ko.py - 한국어 대본, 설명란, 댓글에서 AI 말투를 걷어 내고 점수를 매긴다.

humanizer.py가 한글 비율을 보고 자동으로 부른다. 직접 실행하지 않는다.
  clean: 뜻이 바뀌지 않는 것만 고치고, 판단이 필요한 것은 줄 번호와 함께 알려 준다.
  score: 다섯 항목. 경험칙이며 AI 탐지기가 아니다.
큰따옴표 안의 말과 링크는 건드리지 않는다. 단어 목록은 words_ko.json. 외부로 보내는 것은 없다.
"""
import json
import math
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
HANGUL = re.compile(r'[가-힣]')
TOKEN = re.compile(r'[가-힣A-Za-z0-9]+')
START = r'(^|[.!?]["”’)]*[ \t]+|\n)([ \t]*)'
KEEP = re.compile(r'(?:https?://|www\.)\S+|"[^"\n]*"|“[^”\n]*”')
FILLERS = 'ㅤᅟᅠﾠ'  # 눈에 안 보이는 한글 채움 문자
LOUD = re.compile('[\U0001F680\U0001F525\U0001F4A1✨\U0001F3AF\U0001F447✅\U0001F4C8\U0001F64C\U0001F4AF]')


def is_korean(text):
    text = unicodedata.normalize('NFC', text)
    ko, en = len(HANGUL.findall(text)), len(re.findall(r'[A-Za-z]', text))
    return ko > 0 and ko / (ko + en) >= 0.3


def load():
    with open(os.path.join(HERE, 'words_ko.json'), encoding='utf-8') as f:
        d = json.load(f)
    return d.get('swap', {}), d.get('cut', []), d.get('watch', [])


def loose(phrase):
    return r'\s+'.join(re.escape(p) for p in phrase.split())


def word_start(phrase):
    return r'(?<![가-힣A-Za-z0-9])' + loose(phrase)


def line_of(text, pos):
    return text.count('\n', 0, pos) + 1


def mask(text):
    found = []

    def keep(m):
        found.append(m.group(0))
        return f'\uE000{len(found) - 1}\uE001'
    return KEEP.sub(keep, text), found


def unmask(text, found):
    return re.sub('\uE000(\\d+)\uE001', lambda m: found[int(m.group(1))], text)


def sentences(text):
    """(줄 번호, 문장). 마침표가 없는 대본은 줄바꿈을 문장 끝으로 본다."""
    out = []
    for n, line in enumerate(text.split('\n'), 1):
        for s in re.split(r'(?<=[.!?])["”’)]*\s+', line.strip()):
            if TOKEN.search(s):
                out.append((n, s))
    return out


def ending(s):
    toks = re.findall(r'[가-힣]+', s)
    if not toks or not re.search(r'[가-힣]\W*$', s):
        return ''
    return toks[-1][-2:]


# ---------------------------------------------------------------- 사람이 판단할 것

RULES = [
    ('contrast', r'단순(?:한|히)\s[^.!?\n]{1,40}(?:아닙니다|아니에요|아니라|넘어)', '"단순한 A가 아니라 B" 구도: B만 바로 말하기'),
    ('reveal', r'^\s*(?:그\s)?(?:결과|이유|비결|정답|방법)(?:는|은)요?\?', '한 줄 질문으로 뜸 들이기("결과는?"): 결과부터 말하기'),
    ('opener', r'(?:이번|오늘)\s?(?:영상|시간|포스팅|글)에서는', '"이번 영상에서는" 예고: 바로 본론으로'),
    ('opener', r'(?:에 대해|에 대해서)\s?(?:자세히\s)?(?:알아보|살펴보)', '"~에 대해 알아보겠습니다" 예고: 첫 내용을 바로 말하기'),
    ('opener', r'(?:고민|생각)[^.!?\n]{0,12}(?:해\s?보신|하신|해본)\s?적\s?(?:있으신가요|있나요|있으시죠)', '"~해 보신 적 있으신가요?" 상투적 도입'),
    ('closer', r'(?:도움이\s?되셨|유익한\s?시간|어떠셨나요|여러분의\s?생각은\s?어떠)', '상투적 맺음말: 다음 행동 하나로 끝내기'),
    ('closer', r'(?:구독과\s?좋아요|좋아요와\s?구독|끝까지\s?시청)', '상투적 구독 요청: 구독할 이유를 내 말로'),
    ('passive', r'되어(?:집니다|지는|진다|졌)', '이중 피동("되어지다"): "되다"로'),
    ('translated', r'(?:에 의해|(?:함|하는 데)에?\s?있어|을 가지고 있|를 가지고 있|로 인해|함에 따라)', '번역투("~에 의해, ~에 있어"): 주어를 사람으로 바꾸기'),
    ('hedge', r'(?:라고 할 수 있|다고 볼 수 있|도움이 될 수 있|것으로 보입니다)', '돌려 말하기("~라고 할 수 있습니다"): 단정하거나 근거 대기'),
]


def flags(text):
    found, bare = [], mask(text)[0]
    for n, line in enumerate(bare.split('\n'), 1):
        done = set()
        for group, pattern, why in RULES:
            if group not in done and re.search(pattern, line):
                found.append((n, why))
                done.add(group)
    run, last = [], ''
    sents = sentences(bare)
    for n, s in sents + [(0, '')]:
        e = ending(s)
        if e and e == last:
            run.append(n)
            continue
        if len(run) >= (6 if last.endswith('요') else 4):  # 입말의 '~어요'는 원래 자주 이어진다
            found.append((run[0], f'"~{last}"로 끝나는 문장이 {len(run)}개 연속: 말끝 섞기'))
        run, last = ([n] if e else []), e
    for word, limit in (('통해', 3), ('것입니다', 2), ('수 있습니다', 3)):
        n = len(re.findall(re.escape(word), bare))
        if n >= limit:
            found.append((0, f'"{word}" {n}번: 반복 줄이기'))
    loud = LOUD.findall(text)
    if loud:
        found.append((0, f'AI가 자주 쓰는 이모지 {len(loud)}개'))
    tags = re.findall(r'(?<![\w#])#\w+', bare)
    if len(tags) > 15:
        found.append((0, f'해시태그 {len(tags)}개: 15개가 넘으면 스팸처럼 보임'))
    return sorted(found, key=lambda f: (f[0] == 0, f[0]))


# ---------------------------------------------------------------- clean

def clean(text, hidden_chars, odd_spaces, line_breaks):
    swap, cut, _ = load()
    rep = {'hidden': 0, 'spaces': 0, 'dashes': 0, 'swaps': [], 'cuts': []}
    drop, out = set(hidden_chars(text)), []
    for i, ch in enumerate(text):
        if i in drop or ch in FILLERS:
            rep['hidden'] += 1
        elif ch in odd_spaces or ch in line_breaks:
            out.append('\n' if ch in line_breaks else ' ')
            rep['spaces'] += 1
        else:
            out.append(ch)
    text = unicodedata.normalize('NFC', ''.join(out))  # 맥에서 온 풀어쓴 자모를 합친다
    text, kept = mask(text)
    text = re.sub(r'^([ \t]*)—[ \t]*', r'\1- ', text, flags=re.M)
    text, a = re.subn(r'(?<=[다요죠])[ \t]*—[ \t]*', '. ', text)
    text, b = re.subn(r'[ \t]*—[ \t]*', ', ', text)
    rep['dashes'] = a + b

    for key in sorted(swap, key=len, reverse=True):
        def do_swap(m, new=swap[key]):
            rep['swaps'].append((line_of(m.string, m.start()), m.group(0), new))
            return new
        # "~하는 것이"처럼 앞말에 붙는 표현은 단어 중간에서도 맞는다
        pat = loose(key) if key.startswith('하는 ') else word_start(key)
        text = re.sub(pat, do_swap, text)
    for phrase in sorted(cut, key=len, reverse=True):
        def do_cut(m):
            rep['cuts'].append((line_of(m.string, m.start(2)), m.group(0).strip(' .!?\n')))
            return m.group(1) + m.group(2)
        tail = r'[ \t]*' if phrase.endswith(',') else r'(?:,[ \t]*|[ \t]+)'
        text = re.sub(START + loose(phrase) + tail + r'(?=\S)', do_cut, text)
    text = '\n'.join(l.rstrip() for l in unmask(text, kept).split('\n'))
    return re.sub(r'\n{3,}', '\n\n', text).strip('\n') + '\n', rep


def print_report(name, before, after, rep, out=sys.stderr):
    p = lambda s='': print(s, file=out)
    p(f'정리 완료  {name}')
    for n, label in ((rep['hidden'], '숨은 문자 삭제'), (rep['spaces'], '특수 공백 정리'), (rep['dashes'], '긴 줄표(—)를 쉼표로')):
        if n:
            p(f'  {label}: {n}개')
    if rep['swaps']:
        p(f"  바꾼 표현 ({len(rep['swaps'])}):")
        for n, a, b in sorted(rep['swaps']):
            p(f'    {n}번째 줄  {a} -> {b}')
    if rep['cuts']:
        p(f"  지운 군말 ({len(rep['cuts'])}):")
        for n, a in sorted(rep['cuts']):
            p(f'    {n}번째 줄  "{a}"')
    hits = watch_hits(after)
    if hits:
        p(f"  AI 글에 흔한 단어 ({len(hits)}): {', '.join(dict.fromkeys(hits))}")
    found = flags(after)
    if found:
        p(f'  직접 고칠 곳 ({len(found)}):')
        for n, why in found:
            p(f"    {f'{n}번째 줄' if n else '글 전체'}  {why}")
    if rep['swaps'] or rep['cuts']:
        p('  바꾼 문장은 소리 내어 한 번 읽어 보세요. 뜻이 아니라 글자를 보고 고칩니다.')


# ---------------------------------------------------------------- score

def watch_hits(text):
    watch = sorted(load()[2], key=len, reverse=True)
    if not watch:
        return []
    return [m.group(0) for m in re.finditer('|'.join(word_start(w) for w in watch), mask(text)[0])]


NUMBER = re.compile(r'\d[\d,.]*|(?<![가-힣])(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무|서른|마흔|쉰)\s?'
                    r'(?:명|개|번|시간|달|살|군데|가지|시|곳|잔|권|편|마리)|(?:월|화|수|목|금|토|일)요일|어제|그저께|지난주|지난달|작년')
LATIN = re.compile(r'(?<![#\w])[A-Z][A-Za-z0-9]+')
SPOKEN = re.compile(r'(?:거든요|더라고요|더라구요|잖아요|네요|는데요|죠|요|거든|더라|잖아|했어|였어|었어|았어|야|지)$')
PERSON = re.compile(r'(?<![가-힣])(?:저는|제가|저도|저희|제\s|나는|내가|나도|내\s|우리|여러분)')
CASUAL = re.compile(r'(?<![가-힣])(?:근데|그냥|진짜|솔직히|이건|그건|이게|그게|뭐|좀|막상)(?![가-힣])')


def score(text, hidden_chars, odd_spaces, line_breaks):
    clamp = lambda x: max(0.0, min(100.0, x))
    raw, text = text, unicodedata.normalize('NFC', text)
    bare = re.sub(r'(?:https?://|www\.)\S+', '', text)
    sents, words = sentences(bare), TOKEN.findall(bare)
    nw, checks = max(len(words), 1), {}

    lens = [len(TOKEN.findall(s)) for _, s in sents]
    if len(lens) < 4:
        checks['문장 리듬'] = (50.0, '문장이 적어 판단 어려움')
    else:
        mean = sum(lens) / len(lens)
        cv = math.sqrt(sum((x - mean) ** 2 for x in lens) / len(lens)) / mean
        checks['문장 리듬'] = (clamp((cv - 0.1) / 0.4 * 100), '문장 길이가 비슷비슷함' if cv < 0.3 else '')

    rate = (len(NUMBER.findall(bare)) + len(LATIN.findall(bare))) / nw * 100
    checks['구체성'] = (50.0, '글이 짧아 판단 어려움') if nw < 20 else \
        (clamp(rate / 6 * 100), '숫자, 날짜, 이름이 적음' if rate < 3 else '')

    swap, cut, _ = load()
    hits = watch_hits(text)
    plain = mask(text)[0]
    stock = len(hits) + sum(len(re.findall(word_start(k), plain)) for k in swap) \
        + sum(len(re.findall(START + loose(c), plain)) for c in cut)
    checks['상투어'] = (clamp(100 - stock / nw * 100 * 10), f'{stock}개' + (f": {', '.join(list(dict.fromkeys(hits))[:5])}" if hits else '') if stock else '')

    hidden = len(hidden_chars(raw)) + sum(c in odd_spaces or c in line_breaks or c in FILLERS for c in raw)
    dashes = raw.count('—')
    fp = clamp(100 - (hidden * 3 + dashes) / max(len(raw), 1) * 12000)
    checks['흔적'] = (min(fp, 25.0) if hidden else fp,
                    ', '.join(f'{w} {n}개' for w, n in (('숨은 문자', hidden), ('긴 줄표', dashes)) if n))

    ends = [re.sub(r'\W+$', '', s) for _, s in sents]
    spoken = sum(bool(SPOKEN.search(e)) for e in ends) / max(len(ends), 1)
    shapes = len(flags(text))
    person, casual = bool(PERSON.search(bare)), bool(CASUAL.search(bare))
    notes = [t for ok, t in ((spoken >= 0.3, '입말 어미가 적음'), (person, '나, 저, 여러분이 없음')) if not ok]
    if shapes:
        notes.append(f'직접 고칠 곳 {shapes}개')
    checks['말맛'] = (clamp(35 + 30 * min(spoken / 0.5, 1) + 20 * person + 15 * casual - 8 * shapes), ', '.join(notes))

    total = sum(v for v, _ in checks.values()) / len(checks)
    weakest = min(checks, key=lambda k: checks[k][0])
    low = checks[weakest][0]
    verdict = '너무 짧음: 점수 대신 메모를 보세요' if nw < 20 else '통과' if total >= 75 and low >= 50 else \
        'AI 티가 남' if total < 55 or low < 20 else '다시 보기'
    return checks, total, weakest, verdict


def print_score(name, result):
    checks, total, weakest, verdict = result
    print(f'사람 말투 점수  {name}')
    for k, (v, note) in checks.items():
        full = int(round(v / 5))
        print(f"  [{'#' * full}{'-' * (20 - full)}] {v:3.0f}  {k}  {note}".rstrip())
    print(f'  종합 {total:.0f}점, 가장 약한 항목: {weakest}, 판정: {verdict}')
