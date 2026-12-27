"""奇点扩张的增幅回路: 读卡上的说明, 拆成一条条效果, 按队伍的伤害构成(damage_profile)算这张卡让这队伤害乘多少, 挑最大的。

卡每期都换, 卡名也会换(早几期有「声骸技能强化」「骇破强化」, 现在是「基础伤害强化」), 所以不认卡名, 拆说明里的字:
「条件(…时 / …后) + 加给谁(全队 / 自身 / 敌人受到) + 哪类伤害(普攻 / 热熔 / 霜渐效应 / 震谐 …) + 提升多少」。
nanoka.cc 上 1~20 期的卡(稳态、奇点每两期一样, 共 10 套 40 张)都拆得出来, 原文在单测里。
拆不出来的条件记下来(Card.unknown), 那条效果按一半的时间生效算; 打完的记录会再修正(matrix_model 学每队带每张卡的实际收益)。

同一张卡几条「最终提升」按相加算(同一个乘区), 卡和卡之间只能选一张。
"""
import re
from dataclasses import dataclass

from src.endgame.damage_profile import (
    ANOMALIES, BASIC, ECHO, HEAVY, INTRO, LIB, OFF_STATES, OUTRO, RUPTURE, SKILL, STEADY, STRAIN, SYNC, SYNC_RESPOND,
    effect_damage, member_share,
)

# ---- 条件 ----
ALWAYS = ''
APPLY_ANOMALY = '附加异常'  # 角色附加(某种/随便哪种)异常效应时
ENEMY_ANOMALY = '敌人异常'  # 敌人拥有某种异常效应时(队里有人上这种异常就算)
APPLY_TUNE = '附加偏移'  # 角色附加 X·偏移(谐度·偏移 = 随便哪种)时
ENEMY_TUNE = '敌人偏移'  # 敌人处于 X·偏移 / X·干涉 状态时
SHIELD = '护盾'  # 角色获得护盾时
SYNC_HIT = '响应同奏'  # 角色响应同奏时
DEALT = '造成伤害后'  # 角色造成震谐(骇破…)伤害后
ECHO_CAST = '施放声骸'  # 角色每施放 1 次声骸技能(叠层)
UNKNOWN = '没认出的条件'

TEAM, SELF = '全队', '自身'
PER_CHARACTER = {APPLY_ANOMALY, APPLY_TUNE, SHIELD, SYNC_HIT, DEALT}  # 没写加给谁时, 加给满足条件的那个人

# 条件满足的时间占比(粗估; 打完的记录会修正)
UPTIME = {APPLY_ANOMALY: 0.9, ENEMY_ANOMALY: 0.9, APPLY_TUNE: 0.85, ENEMY_TUNE: 0.85, SYNC_HIT: 0.85, DEALT: 0.9,
          ECHO_CAST: 1.0, UNKNOWN: 0.5}
TEAM_SHIELD_UPTIME = 0.5  # 队里有给全队上盾的(布兰特、千咲): 每个人「获得护盾」后 2 秒那种, 大概一半时间
STACK_FILL = 0.6  # 叠层的效果平均叠到满层的这么多

TYPE_WORDS = (LIB, SKILL, ECHO, BASIC, HEAVY, INTRO, OUTRO)
ELEMENT_WORDS = ('冷凝', '热熔', '导电', '气动', '衍射', '湮灭')
RESPONSE_WORDS = (RUPTURE, STRAIN, STEADY)
TUNE_KINDS = '谐度|震谐|集谐|骇破|恒谐'
ANOMALY_KINDS = '|'.join(ANOMALIES)

# OCR 偶尔读成繁体: 说明里会出现的字换回简体
_SIMPLIFIED = str.maketrans({
    '異': '异', '諧': '谐', '壞': '坏', '聲': '声', '應': '应', '體': '体', '擊': '击', '協': '协', '傷': '伤',
    '強': '强', '擴': '扩', '張': '张', '點': '点', '熱': '热', '導': '导', '電': '电', '氣': '气', '動': '动',
    '滅': '灭', '響': '响', '輪': '轮', '護': '护', '終': '终', '時': '时', '續': '续', '漸': '渐', '層': '层',
    '隊': '队', '員': '员', '鳴': '鸣', '僅': '仅', '對': '对', '敵': '敌', '獲': '获', '態': '态', '與': '与',
    '並': '并', '無': '无', '觸': '触', '發': '发', '効': '效', '額': '额', '週': '周', '盪': '荡', '湧': '涌',
    '幹': '干', '騷': '骚',
})
_DOT_RE = re.compile(r'(?<=[一-鿿])[·•・‧.．](?=[一-鿿])')
_BRACKETS = re.compile(r'[【】\[\]「」『』〔〕\s]')
_AMOUNT_RE = re.compile(r'(?:提升|提高|增加|加深)(?:至)?(\d{1,3}(?:\.\d{1,2})?)%')
_CAP_RE = re.compile(r'^最(?:多|高)(?:可)?(?:提升)?(?:至)?(\d{1,3}(?:\.\d{1,2})?)%')
_STACKS_RE = re.compile(r'(?:最大可?|最多可?|可)叠加(\d{1,2})[层次]')
_DURATION_RE = re.compile(r'持续\d+(?:\.\d+)?秒')

# (条件, 正则): 一句话里认出条件以后, 这句后面的效果都带着它; 条件那几个字从效果里去掉(别把条件里的「虚湮」当成加虚湮伤害)
_CONDITIONS = (
    (ENEMY_ANOMALY, re.compile(r'敌人(?:身上)?(?:拥有|处于|带有)((?:(?:%s)(?:效应)?[和与或及、]?)+)(?:效应)?(?:状态)?时'
                               % ANOMALY_KINDS)),
    (ENEMY_TUNE, re.compile(r'敌人(?:身上)?处于((?:(?:%s)(?:偏移|干涉)(?:状态)?[和与或及、]?)+)(?:状态)?时'
                            % TUNE_KINDS)),
    (APPLY_ANOMALY, re.compile(r'附加(异常效应|(?:(?:%s)(?:效应)?[和与或及、]?)+)(?:效应)?时' % ANOMALY_KINDS)),
    (APPLY_TUNE, re.compile(r'附加((?:(?:%s)(?:偏移|干涉)(?:状态)?[和与或及、]?)+)(?:状态)?时' % TUNE_KINDS)),
    (SHIELD, re.compile(r'获得护盾(?:时|后)')),
    (SYNC_HIT, re.compile(r'响应同奏(?:时|后)')),
    (DEALT, re.compile(r'造成((?:震谐|骇破|恒谐|集谐)(?:伤害)?)(?:时|后)')),
    (ECHO_CAST, re.compile(r'每(?:次)?(?:施放|释放)\d*次?声骸技能')),
)
_OTHER_CONDITION = re.compile(r'(?:时|后)$')  # 「…时」「…后」结尾但上面都不是: 没见过的条件


@dataclass(frozen=True)
class Effect:
    """卡上一条效果: amount 提升多少(0.25; 叠层的已按满层 x STACK_FILL 折过); targets 加哪类伤害(() = 全部;
    '共鸣解放' / '热熔' / '霜渐效应' / '震谐'); who 加给谁(TEAM / SELF); when 条件; kinds 条件里点名的
    (异常效应名、'震谐偏移' / '集谐干涉'; () = 随便哪种); text 原文这一段。"""
    amount: float
    targets: tuple = ()
    who: str = TEAM
    when: str = ALWAYS
    kinds: tuple = ()
    text: str = ''

    def describe(self):
        """「附加异常(霜渐)时 全队全部伤害+25%」「造成震谐伤害后 自身全部伤害+30%」"""
        target = '/'.join(self.targets) or '全部'
        kinds = '/'.join(self.kinds)
        if self.when == DEALT:
            when = f'造成{kinds or "谐度"}伤害后 '
        elif self.when:
            when = f'{self.when}({kinds})时 ' if kinds else f'{self.when}时 '
        else:
            when = ''
        return f'{when}{self.who}{target}伤害+{self.amount * 100:.0f}%'


@dataclass(frozen=True)
class Card:
    title: str
    effects: tuple = ()
    unknown: tuple = ()  # 认不出的条件(原文)

    def describe(self):
        return '; '.join(effect.describe() for effect in self.effects) or '没拆出效果'


def signature(card):
    """卡的效果, 不含原文(OCR 读出来标点、换行会差一点): 卡名每期一样、内容会换(S18 → S20 通用强化从加共鸣解放改成
    加共鸣技能、异常效应强化从霜渐改成聚爆), 带卡打出来学到的修正只能用在效果一样的卡上。"""
    return tuple((effect.amount, effect.targets, effect.who, effect.when, effect.kinds) for effect in card.effects)


def normalize(text):
    """OCR 读到的说明 -> 好拆的样子: 繁体换简体、去空白和括号、「谐度·偏移」去点、句号分号统一成「。」逗号统一成「，」。"""
    text = str(text or '').translate(_SIMPLIFIED).replace('％', '%')
    text = _BRACKETS.sub('', text)
    text = _DOT_RE.sub('', text)
    text = re.sub(r'[；;。!！:：]', '。', text)
    text = re.sub(r'[,，]', '，', text)
    return text


def join_lines(lines):
    """一张卡几行说明(从上到下) -> 一段。上一行以「秒」「%」结尾(句末标点 OCR 没读出来)补一个句号。"""
    out = ''
    for line in lines:
        line = str(line or '').strip()
        if not line:
            continue
        if out and re.search(r'(秒|%|％)$', out):
            out += '。'
        out += line
    return out


def _kinds_of(when, text):
    if when in (APPLY_ANOMALY, ENEMY_ANOMALY):
        return tuple(dict.fromkeys(re.findall(ANOMALY_KINDS, text)))
    if when in (APPLY_TUNE, ENEMY_TUNE):
        found = tuple(dict.fromkeys(a + b for a, b in re.findall(rf'({TUNE_KINDS})(偏移|干涉)', text)))
        return tuple(kind for kind in found if not kind.startswith('谐度'))  # 谐度·偏移 = 随便哪种偏移
    if when == DEALT:
        return tuple(dict.fromkeys(re.findall(r'震谐|骇破|恒谐|集谐', text)))
    return ()


def _targets(head):
    """「提升」前面那段 -> 加哪类伤害。"""
    anomalies = ANOMALIES if '异常效应' in head else [name for name in ANOMALIES if name in head]
    if anomalies and '效应' in head:
        return tuple(effect_damage(name) for name in anomalies)
    found = [word for word in RESPONSE_WORDS if re.search(rf'{word}(?!偏移|干涉)', head)]
    found += [word for word in TYPE_WORDS if word in head]
    found += [word for word in ELEMENT_WORDS if word in head]
    return tuple(dict.fromkeys(found))


def _who(head, when):
    if '全队' in head or '队伍中' in head or '所有角色' in head:
        return TEAM
    if '自身' in head:
        return SELF
    if '敌人' in head or '目标' in head or head.startswith(('受到', '使其受到', '其受到')) or '我方' in head:
        return TEAM
    return SELF if when in PER_CHARACTER else TEAM


def parse_sentence(sentence, conditions=_CONDITIONS, worth=None):
    """一句话(normalize 过, 不带句号) -> ([Effect], [认不出的条件])。conditions: 认哪些条件; worth(这一段) = 这种加成折成
    最终伤害算几成, 不给都算十成(矩阵的卡写的都是「最终提升」, 深塔的干扰还有攻击、暴击伤害这些, 见 tower_buffs)。"""
    effects, unknown = [], []
    when, kinds = ALWAYS, ()
    last = None  # 这句上一条效果(后面的「最多提升至 30%」「最大可叠加 5 层」是说它的), 和它算几成
    for clause in sentence.split('，'):
        if not clause:
            continue
        for kind, pattern in conditions:
            match = pattern.search(clause)
            if match:
                when, kinds = kind, _kinds_of(kind, match[0])
                clause = clause[:match.start()] + clause[match.end():]
                break
        cap = _CAP_RE.search(clause)
        if cap and last is not None:
            effects[last[0]] = _with_amount(effects[last[0]], float(cap[1]) / 100 * last[1] * STACK_FILL)
            continue
        stacks = _STACKS_RE.search(clause)
        if stacks and last is not None:
            effects[last[0]] = _with_amount(effects[last[0]], effects[last[0]].amount * int(stacks[1]) * STACK_FILL)
            continue
        amount = _AMOUNT_RE.search(clause)
        if amount is None:
            if _OTHER_CONDITION.search(clause) and not _DURATION_RE.search(clause) and '清空' not in clause:
                when, kinds = UNKNOWN, ()
                unknown.append(clause)
            continue
        head, share = clause[:amount.start()], 1.0 if worth is None else worth(clause)
        effects.append(Effect(float(amount[1]) / 100 * share, _targets(head), _who(head, when), when, kinds, clause))
        last = len(effects) - 1, share
    return effects, unknown


def parse_card(title, text):
    """卡名 + 说明 -> Card。"""
    effects, unknown = [], []
    for sentence in normalize(text).split('。'):
        found, missed = parse_sentence(sentence)
        effects += found
        unknown += missed
    return Card(str(title or ''), tuple(effects), tuple(unknown))


def _with_amount(effect, amount):
    return Effect(amount, effect.targets, effect.who, effect.when, effect.kinds, effect.text)


# ---------------- 算这队吃多少 ----------------

def _sync_givers(team):
    return [member for member in team.members if SYNC in member.damage.traits]


def member_uptime(effect, member, team):
    """这个人满足这条效果的条件的时间占比(0 = 不满足)。"""
    when, kinds = effect.when, effect.kinds
    applies = member.damage.applies
    if when in (ALWAYS, ECHO_CAST):
        return 1.0
    if when in (APPLY_ANOMALY, ENEMY_ANOMALY):
        hit = any(kind in applies for kind in kinds) if kinds else any(name in applies for name in ANOMALIES)
        return UPTIME[when] if hit else 0.0
    if when in (APPLY_TUNE, ENEMY_TUNE):
        hit = any(kind in applies for kind in kinds) if kinds else any(state in applies for state in OFF_STATES)
        return UPTIME[when] if hit else 0.0
    if when == SHIELD:
        team_shield = TEAM_SHIELD_UPTIME if any(other.damage.team_shield for other in team.members) else 0.0
        return max(member.damage.shield, team_shield)
    if when == SYNC_HIT:
        others = [giver for giver in _sync_givers(team) if giver.name != member.name]
        return UPTIME[when] if SYNC_RESPOND in member.damage.traits and others else 0.0
    if when == DEALT:
        return UPTIME[when] if any(member.damage.share(kind) > 0 for kind in kinds or RESPONSE_WORDS) else 0.0
    return UPTIME[UNKNOWN]


def _target_share(member, targets):
    if not targets:
        return 1.0
    return min(1.0, sum(member_share(member, target) for target in targets))


def coverage(effect, team):
    """这条效果实际加到全队伤害的多少(0~1): 加给全队的看队里有没有人满足条件; 加给自身的只算满足条件的人打的伤害。"""
    if effect.who == TEAM:
        uptime = max((member_uptime(effect, member, team) for member in team.members), default=0.0)
        return uptime * sum(member.weight * _target_share(member, effect.targets) for member in team.members)
    return sum(member.weight * member_uptime(effect, member, team) * _target_share(member, effect.targets)
               for member in team.members)


def card_gain(card, team):
    """这张卡让这队的伤害乘多少(1.0 = 没用)。"""
    return 1.0 + sum(effect.amount * coverage(effect, team) for effect in card.effects)


def rank_cards(cards, team, corrections=None):
    """[(卡名, 增伤倍数)] 从高到低。corrections {卡名: 打出来比估的强多少(学到的)}; 一样高按原来的顺序。"""
    corrections = corrections or {}
    scored = [(card.title, card_gain(card, team) * corrections.get(card.title, 1.0)) for card in cards]
    order = sorted(range(len(scored)), key=lambda index: (-round(scored[index][1], 4), index))
    return [scored[index] for index in order]


CARD_CLOSE = 0.04  # 最好的两张估的倍数差不到这么多: 拿不准, 有空的重打机会就换另一张打一次比比


def close_second(ranking, tried=()):
    """排第二的卡和第一差得不多、这队没带它打过: 返回它的名字(拿来比); 不然 None。"""
    if len(ranking) < 2:
        return None
    (_best, top), (second, value) = ranking[0], ranking[1]
    if top <= 0 or second in tried:
        return None
    return second if (top - value) / top < CARD_CLOSE else None


def describe_ranking(ranking):
    return ' > '.join(f'{title} x{gain:.2f}' for title, gain in ranking)


def cards_for(titles, texts):
    """页面上这几张卡(按位置的卡名) + 这期存的 {卡名: 说明} -> [Card]; 有一张没存过说明 None。"""
    titles = [title for title in titles or () if title]
    if not titles or any(title not in (texts or {}) for title in titles):
        return None
    return [parse_card(title, texts[title]) for title in titles]
