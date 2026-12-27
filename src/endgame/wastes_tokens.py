"""冥歌海墟的信物(12-09 实机「信物一览」, 名字照游戏里的全名): 每层上半、下半的队各带一个, 都是 buff。

- 黄金信物(金): 每期换三个, 名字、效果都换; 这期是哪三个打本时点开读(存 cache, 换期作废), 已知的几期内置(GOLD_PERIODS,
  nanoka.cc 上游戏数据的原文)。名字还不知道时按信物一览上从左到右叫「黄金信物1~3」。一期每个最多用 2 次;
- 精铸信物(紫): 狂欢者—船长印章(所有属性伤害加深 25%)、四个「—长夜孤灯」(敌人受到最终伤害 +15%, 再各加一样),
  每个最多用 2 次; 眷属-珍奇契约不限次数, 但要世界探索解锁(没解锁按钮是「未解锁」), 不自动挑;
- 漂流信物(蓝): 审判 / 布道 / 游猎-遗落令旗, 不限次数;
- 斑驳信物(绿): 冷凝 / 衍射 / 热熔 / 导电 / 气动 / 湮灭-锈蚀古币(那个属性伤害 +20%), 不限次数。
次数是整个冥歌海墟一期共用的(禁忌海域、再生海域的信物一览上次数一样); 无尽湍渊里都不限次数(列表上是 ∞)。

自动挑(12-20 起): 按这队的伤害构成算每个信物让这队伤害乘多少(token_gain), 乘得多的先挑。说明原文借深塔深境干扰的拆法
(tower_buffs, 「条件 + 加给谁 + 哪类伤害 + 提升多少」), 和矩阵的增幅卡一样看谁上什么异常、偏移, 打什么类型的伤害。
配队时难的层先挑(11 → 1), 次数按每个 2 次算; 打本时按信物一览上读到的次数再挑。
配队表里存选了哪个: 全名(金色也是这期的名字, 换期了就对不上, 按自动挑); 12-20 以前存的「黄金信物1~3」是 12-09 那期的。
"""
import datetime
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ok import Logger
from src.char.BaseChar import Elements
from src.endgame.characters import ELEMENT_ZH
from src.endgame.matrix_cards import _AMOUNT_RE, normalize as card_text
from src.endgame.tower_buffs import floor_gain, parse_buffs

logger = Logger.get_logger(__name__)

GOLD, PURPLE, BLUE, GREEN = 'gold', 'purple', 'blue', 'green'
TIER_ZH = {GOLD: '金', PURPLE: '紫', BLUE: '蓝', GREEN: '绿'}
TIER_ROWS = {GOLD: '黄金信物', PURPLE: '精铸信物', BLUE: '漂流信物', GREEN: '斑驳信物'}  # 信物一览每排左上的字
LIMITED_USES = 2
AUTO = ''  # 存的选择: 空 = 自动挑
CACHE_FILE = Path('cache') / 'endgame' / 'wastes_tokens.json'


@dataclass(frozen=True)
class Token:
    name: str  # 游戏里的全名(横线照游戏: 紫色的「—」, 别的「-」); 金色这期的名字还不知道时是「黄金信物1」(从左数第几个)
    tier: str
    element: object = None  # 金色、绿色: 对哪个属性(看说明认的; 金色不一定有)
    rank: int = 0  # 一样有用时的先后, 大的先挑; 0 = 不自动挑
    effect: str = ''  # 效果(下拉里悬停显示)
    unlimited: bool = False  # 紫色里也有不限次数的(眷属-珍奇契约)
    title: str = ''  # 金色: 这期游戏里的名字(知道了才有)
    desc: str = ''  # 游戏里的说明原文(算这队吃多少用; 金色没读到是空的)

    @property
    def limited(self):
        """一期只能用 2 次(无尽湍渊除外)。"""
        return self.tier in (GOLD, PURPLE) and not self.unlimited

    @property
    def key(self):
        return normalize(self.name)


def normalize(text):
    """比名字用: 去掉横线、点、省略号、空格(OCR 常把「—」认成「一」, 名字里本来没有「一」)。"""
    return re.sub(r'[\s\-—–―一·•.…。]', '', str(text or ''))


# ---- 金色: 每期三个; 这期的名字、说明打本时读(cache), 还没读过用这里已知的 ----
GOLD_COUNT = 3
GOLD_PERIOD_START = datetime.datetime(2026, 11, 23, 4, 0)  # 冥歌海墟四周一期, 早上 4 点换
GOLD_PERIOD_DAYS = 28
GOLD_PERIODS = (  # (开始, 结束, ((名字, 说明), …) 信物一览从左到右)
    (datetime.datetime(2026, 11, 23, 4, 0), datetime.datetime(2026, 12, 21, 4, 0), (
        ('那倒映彼方的明镜', '角色附加虚湮效应时，造成伤害最终提升60%，持续15秒。'),
        ('那灵感涌现的巧技', '角色附加电磁效应时，自身造成伤害最终提升65%，持续20秒。'
                       '角色响应同奏时，自身造成导电伤害最终提升60%，持续20秒。'),
        ('那点燃永夜的炬火', '气动最终伤害提升35%，敌方受到声骸技能最终伤害提升30%。'),
    )),
    (datetime.datetime(2026, 12, 21, 4, 0), datetime.datetime(2027, 1, 18, 4, 0), (
        ('那逐浪浮沉的幽寂', '角色附加谐度·偏移时，全队攻击提升30%，暴击伤害提升60%。'),
        ('那踏碎夜幕的回声', '角色变奏入场后，热熔伤害最终提升25%，持续15秒。角色普攻伤害最终提升30%。'),
        ('那射猎沧澜的咏赞', '角色造成的声骸伤害最终提升50%。'),
    )),
)
GOLD_DEFAULT = GOLD_PERIODS[0][2]  # 12-09 实机读的那期: 12-20 以前配队表里存的「黄金信物1~3」指的是这三个
LEGACY_GOLD_RE = re.compile(r'^黄金信物([1-3])$')
GOLD_GUESS = 0.3  # 说明没读到、只知道对哪个属性的金色: 当成这个属性伤害最终提升这么多
# 金色说明里出现这些字就算对这个属性(悬停、日志里写; 先认效应名, 再认属性名)
GOLD_KEYWORDS = (
    (Elements.HAVOC, ('虚湮', '湮灭')),
    (Elements.ELECTRIC, ('电磁', '导电')),
    (Elements.WIND, ('风蚀', '气动')),
    (Elements.FIRE, ('聚爆', '热熔')),
    (Elements.ICE, ('霜渐', '冷凝')),
    (Elements.SPECTRO, ('光噪', '衍射')),
)
_LAMP = '敌人受到最终伤害 +15%, '
_LAMP_DESC = '敌人受到最终伤害提升15%，'
PURPLE_TOKENS = (  # 信物一览里从左到右
    Token('眷属-珍奇契约', PURPLE, effect='召唤一个声骸协同作战(世界探索解锁)', unlimited=True,
          desc='召唤一名声骸协同作战，不会受到玩家角色伤害'),
    Token('狂欢者—船长印章', PURPLE, rank=90, effect='所有属性伤害加深 25%', desc='所有属性伤害加深25%'),
    Token('镌刻者—长夜孤灯', PURPLE, rank=81, effect=_LAMP + '敌人受到震谐伤害 +50%',
          desc=_LAMP_DESC + '敌人受到震谐伤害提升50%。'),
    Token('希冀者—长夜孤灯', PURPLE, rank=82, effect=_LAMP + '对集谐·干涉、集谐·偏移状态的敌人最终伤害 +15%',
          desc=_LAMP_DESC + '我方对处于集谐·干涉或集谐·偏移状态下的敌人造成的最终伤害提升15%。'),
    Token('编造者—长夜孤灯', PURPLE, rank=84, effect=_LAMP + '声骸技能最终伤害 +25%',
          desc=_LAMP_DESC + '角色造成的声骸技能最终伤害提升25%。'),
    Token('慰藉者—长夜孤灯', PURPLE, rank=83, effect=_LAMP + '给敌人加异常效应时最终伤害 +15%(30 秒)',
          desc=_LAMP_DESC + '角色为敌人添加异常效应时，最终伤害提升15%，持续30秒。'),
)
BLUE_TOKENS = (
    Token('审判-遗落令旗', BLUE, rank=40, effect='放变奏技能后全队暴击伤害 +40%(15 秒)',
          desc='角色施放变奏技能后，全队暴击伤害提升40%，持续15秒'),
    Token('布道-遗落令旗', BLUE, rank=39, effect='每次普攻伤害让下一次普攻伤害加深 4%, 最多 5 层(15 秒)',
          desc='角色每次造成普攻伤害时，使下一次普攻伤害加深4%，最多叠加5层，持续15秒'),
    Token('游猎-遗落令旗', BLUE, rank=38, effect='每次造成伤害让下一次重击伤害加深 4%, 最多 5 层(15 秒)',
          desc='角色每次造成伤害时，使下一次重击伤害加深4%，最多叠加5层，持续15秒'),
)
# 绿色古币在信物一览里从左到右的属性(格子按位置认)
GREEN_ORDER = (Elements.ICE, Elements.SPECTRO, Elements.FIRE, Elements.ELECTRIC, Elements.WIND, Elements.HAVOC)
GREEN_TOKENS = tuple(Token(f'{ELEMENT_ZH[element]}-锈蚀古币', GREEN, element, rank=50,
                           effect=f'{ELEMENT_ZH[element]}伤害 +20%', desc=f'{ELEMENT_ZH[element]}伤害提升20%')
                     for element in GREEN_ORDER)
GOLD_RANK = 100


def gold_name(index):
    """第 index 个(从 0 数)金色信物名字还不知道时叫什么。"""
    return f'黄金信物{index + 1}'


def gold_element(text):
    """金色信物的说明 → 对哪个属性(认不出 None)。"""
    for element, words in GOLD_KEYWORDS:
        if any(word in str(text or '') for word in words):
            return element
    return None


def known_desc(title):
    """内置的几期里这个金色的说明(没有 '')。"""
    key = normalize(title)
    for _start, _end, gold in GOLD_PERIODS:
        for name, desc in gold:
            if key and normalize(name) == key:
                return desc
    return ''


def gold_period(now=None):
    """now 那期的金色((名字, 说明), …); 内置里没有这期 ()。"""
    now = now or datetime.datetime.now()
    for start, end, gold in GOLD_PERIODS:
        if start <= now < end:
            return gold
    return ()


def period_end(when):
    """when 那期什么时候结束(四周一期, 早上 4 点换)。"""
    span = datetime.timedelta(days=GOLD_PERIOD_DAYS)
    return GOLD_PERIOD_START + span * ((when - GOLD_PERIOD_START) // span + 1)


def _gold_item(item):
    """存的 / 传进来的一个金色 -> (名字, 说明, 属性): (名字, 说明), 以前的 (名字, 属性) 都认。"""
    title = str(item[0] or '') if item else ''
    second = item[1] if len(item) > 1 else ''
    if isinstance(second, str):
        return title, second, None
    return title, '', second


def gold_tokens(gold=None):
    """这期的金色信物(从左到右): gold = [(游戏里的名字, 说明)](打本时读到的 / 内置的; 没读到的位置名字是 '')。
    说明没读到的, 名字是内置里有的照内置的补。"""
    gold = list(gold or ())
    tokens = []
    for index in range(max(GOLD_COUNT, len(gold))):
        title, desc, element = _gold_item(gold[index]) if index < len(gold) else ('', '', None)
        desc = desc or known_desc(title)
        element = gold_element(desc) or element
        if desc:
            effect = desc
        elif title:
            effect = f'说明没读到(对{ELEMENT_ZH[element]}属性)' if element in ELEMENT_ZH else '说明没读到'
        else:
            effect = '这期的还没读过(开一次自动海墟会读)'
        tokens.append(Token(title or gold_name(index), GOLD, element, rank=GOLD_RANK, effect=effect, title=title,
                            desc=desc))
    return tuple(tokens)


def catalog(gold=None):
    """这期全部信物(金、紫、蓝、绿的顺序, 和信物一览一样)。"""
    return gold_tokens(gold) + PURPLE_TOKENS + BLUE_TOKENS + GREEN_TOKENS


def pick_label(name):
    """配队表里存的名字 -> 显示的名字: 12-20 以前存的「黄金信物N」是 12-09 那期第 N 个。"""
    legacy = LEGACY_GOLD_RE.match(normalize(name))
    return GOLD_DEFAULT[int(legacy[1]) - 1][0] if legacy else str(name or '')


def find_token(name, tokens):
    """按名字找(全名、金色这期的名字、OCR 出来缺字/省略号的前半截都行); 找不到 None。
    「黄金信物N」是 12-20 以前配队表按位置存的金色, 指 12-09 那期的(换期了就找不到)。"""
    key = normalize(pick_label(name))
    if not key:
        return None
    keys = [(token, token.key, normalize(token.title)) for token in tokens]
    for token, full, title in keys:
        if key in (full, title):
            return token
    if len(key) >= 2:
        matches = [token for token, full, title in keys if full.startswith(key) or (title and title.startswith(key))]
        if len(matches) == 1:
            return matches[0]
    return None


# ---- 这个信物让一支队伤害乘多少 ----

# 信物说明和深塔干扰的写法差一点: 换成深塔那边认得的说法再拆(先 normalize: 去掉了「·」、空格)
_TOKEN_DIALECT = (
    (re.compile(r'该信物在冥歌海墟中[^。]*'), ''),
    (re.compile(r'(?:角色)?每次造成伤害时，'), ''),  # 游猎: 打什么伤害都叠, 当一直有
    (re.compile(r'添加'), '附加'),
    (re.compile(r'(?:我方)?对处于([^，。]*?)(?:状态)?下?的敌人造成的'), r'敌人处于\1时，'),  # 希冀者
    (re.compile(r'变奏入场后'), '施放变奏技能后'),
)
_WHO_WORDS = ('全队', '队伍中', '所有角色', '自身', '敌人', '目标', '我方', '受到')


def _carry_team(text):
    """「全队攻击提升30%，暴击伤害提升60%」: 后半句没写加给谁, 也是全队的(矩阵卡的拆法没写的按条件算给自己)。"""
    sentences = []
    for sentence in text.split('。'):
        clauses, team = [], False
        for clause in sentence.split('，'):
            if '全队' in clause:
                team = True
            elif team and _AMOUNT_RE.search(clause) and not any(word in clause for word in _WHO_WORDS):
                clause = '全队' + clause
            clauses.append(clause)
        sentences.append('，'.join(clauses))
    return '。'.join(sentences)


@lru_cache(maxsize=256)
def token_buffs(desc):
    """说明原文 -> tower_buffs.FloorBuffs(一条条效果, 加成已折成最终伤害)。"""
    text = card_text(desc)
    for pattern, word in _TOKEN_DIALECT:
        text = pattern.sub(word, text)
    return parse_buffs(_carry_team(text))


def token_gain(token, team):
    """带这个信物让这队(damage_profile.TeamDamage)的伤害乘多少(1.0 = 没用)。说明没有的: 金色只知道对哪个属性就当那个属性
    伤害最终提升 GOLD_GUESS, 别的当没用。"""
    desc = token.desc
    if not desc and token.tier == GOLD and token.element in ELEMENT_ZH:
        desc = f'{ELEMENT_ZH[token.element]}伤害最终提升{round(GOLD_GUESS * 100)}%'
    return floor_gain(token_buffs(desc), team) if desc else 1.0


def preference(team, tokens):
    """这队自动挑信物的先后 [Token]: 让这队伤害乘得多的在前(token_gain), 一样多按 rank; 不自动挑的(rank 0)、对这队没用的
    不列。"""
    scored = [(round(token_gain(token, team), 4), token) for token in tokens if token.rank > 0]
    scored = [(gain, token) for gain, token in scored if gain > 1.0]
    scored.sort(key=lambda item: (-item[0], -item[1].rank))
    return [token for _gain, token in scored]


def left(token, supply, endless=False):
    """这个信物还能用几次: supply = {全名: 次数}(没记的按 2 次); 不限次数的(蓝、绿、无尽湍渊)给个大数。"""
    if endless or not token.limited:
        return 99
    return supply.get(token.name, LIMITED_USES)


def spend(token, supply, endless=False):
    if token is not None and token.limited and not endless:
        supply[token.name] = left(token, supply) - 1


def choose(team, supply, tokens, wanted=AUTO, endless=False):
    """一支队(TeamDamage)带哪个: (Token 或 None, 提示)。wanted = 用户给这格选的全名: 次数够就用它, 用完了、这期没有了按
    自动挑并提示。"""
    note = ''
    if wanted:
        token = find_token(wanted, tokens)
        if token is not None and left(token, supply, endless) > 0:
            return token, ''
        note = f'{pick_label(wanted)}这期没有了' if token is None else f'{token.name}两次用完了'
    for token in preference(team, tokens):
        if left(token, supply, endless) > 0:
            return token, f'{note}, 改带{token.name}' if note else ''
    return None, note


def token_tip(token):
    """下拉里悬停的说明。"""
    head = f'{TIER_ZH[token.tier]}色 · {token.name}'
    uses = '一期最多用 2 次(无尽湍渊不限)' if token.limited else '不限次数'
    return '\n'.join(part for part in (head, token.effect, uses) if part)


# ---- 打本时读到的本期金色信物(换期了会自己作废) ----

def _read_cache(path):
    try:
        with open(path, encoding='utf-8') as file:
            raw = json.load(file)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.warning(f'endgame: read {path} failed: {e}')
        return {}
    return raw if isinstance(raw, dict) else {}


def _parse_time(text):
    try:
        return datetime.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def _cache_expired(raw, gold, now):
    """存的金色过期了没有: 记了刷新时间按它; 没记的按存的那天算那期的结束; 都没有(12-20 以前存的)看名字是内置哪一期的。"""
    if isinstance(raw.get('expires'), str):
        expires = _parse_time(raw['expires'])
        return expires is None or now >= expires
    saved = _parse_time(raw.get('saved'))
    if saved is not None:
        return now >= period_end(saved)
    titles = {normalize(title) for title, *_rest in gold if title}
    for start, end, known in GOLD_PERIODS:
        if titles and titles <= {normalize(name) for name, _desc in known}:
            return not start <= now < end
    return False


def load_gold(path=None, now=None):
    """[(游戏里的名字, 说明)](从左到右): 打本时读到、还没换期的; 没读过用内置的这期(GOLD_PERIODS); 都没有 []。"""
    path = path or CACHE_FILE
    now = now or datetime.datetime.now()
    raw = _read_cache(path)
    gold = []
    for item in raw.get('gold') if isinstance(raw.get('gold'), list) else ():
        if isinstance(item, list) and item and isinstance(item[0], str):
            second = item[1] if len(item) > 1 else ''
            desc = second if isinstance(second, str) and second not in Elements.__members__ else ''
            gold.append((item[0], desc))
    if any(title for title, _desc in gold) and not _cache_expired(raw, gold, now):
        return [(title, desc or known_desc(title)) for title, desc in gold]
    return [tuple(item) for item in gold_period(now)]


def save_gold(gold, refresh=None, path=None, now=None):
    """存这期的金色信物 [(名字, 说明)]; refresh = 地图上读到的离刷新还有多久(记过期时间, 换期以后不用)。"""
    path = Path(path or CACHE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    now = now or datetime.datetime.now()
    data = {'gold': [[title, desc] for title, desc, _element in (_gold_item(item) for item in gold)],
            'saved': now.isoformat(timespec='minutes')}
    if refresh is not None:
        data['expires'] = (now + refresh).isoformat(timespec='minutes')
    with open(path, 'w', encoding='utf-8') as file:
        json.dump(data, file, ensure_ascii=False, indent=1)
