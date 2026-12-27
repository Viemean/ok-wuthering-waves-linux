"""轴目录: 打本能用的每一支队伍, 带上来源、类别、适用模式、命座要求、号位。

来源:
- 工坊: 工坊索引(teams.json)里的每一份代码。索引缓存在 cache/endgame/, 没网也能看上次的。
- 本地: configs/custom_teams 里正在生效的队伍代码, 以及 configs/custom_team_variants 里存档的其它版本。
  和工坊某一份是同一份(成员 + 名字 + 作者 + 版本都一样)就并成一条, 只记「本地已经有了, 在哪」。
- 内置: 内置角色代码(src/char)的标准队, 没有轴的时候用它; 冥歌海墟只用这一类。

类别和号位、命座、漂泊者形态都是从工坊名字和说明里读出来的(作者写法五花八门, 见 parse_*), 读不准的在
src/endgame/axis_overrides.json 里按文件名手工校正。
"""
import json
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from ok import Logger

from src.char.BaseChar import Elements
from src.char.CharFactory import char_dict
from src.char.CustomCharLoader import (
    TEAM_MANIFEST_FILE, get_custom_team_folder, get_team_key, list_custom_teams, normalize_team,
    team_runs_custom_code,
)
from src.endgame.characters import (
    DUAL_MODES, ROVER, ROVER_FORM_BY_TEAMMATE, ROVER_FORM_WORDS, ROVER_FORM_ZH, ROVER_FORMS, char_info,
    class_from_display,
    match_member, short_names, team_modes,
)

logger = Logger.get_logger(__name__)

SOURCE_WORKSHOP = 'workshop'
SOURCE_LOCAL = 'local'
SOURCE_NATIVE = 'native'
SOURCE_GENERIC = 'generic'

KIND_WHEELCHAIR = 'wheelchair'  # 轮椅: 容错高, 打本优先
KIND_NORMAL = 'normal'
KIND_ADVANCED = 'advanced'  # 椰果/极限/进阶: 吃操作和练度, 默认不选
KIND_FARM = 'farm'  # 刷 4C/速刷: 打本不用
KIND_NATIVE = 'native'  # 内置代码的标准队
KIND_GENERIC = 'generic'  # 按定位凑的, 没人适配过
KIND_OWN = 'own'  # 配队表里自己挑的三个人, 没有现成的轴也不是内置标准队: 内置代码打(只在指定的格子里有)
KIND_FILL = 'fill'  # 主C+副C+辅助凑不齐一套了(多半是辅助不够), 剩下的人三个一队凑满队数: 内置代码打

KIND_LABELS = {
    KIND_WHEELCHAIR: '轮椅', KIND_NORMAL: '普通', KIND_ADVANCED: '进阶', KIND_FARM: '刷图',
    KIND_NATIVE: '内置', KIND_GENERIC: '凑的', KIND_OWN: '自选', KIND_FILL: '凑数',
}
SOURCE_LABELS = {SOURCE_WORKSHOP: '工坊', SOURCE_LOCAL: '本地', SOURCE_NATIVE: '内置', SOURCE_GENERIC: '内置'}

MODE_TOWER = 'tower'
MODE_MATRIX = 'matrix'
MODE_WASTES = 'wastes'
MODE_LABELS = {MODE_TOWER: '逆境深塔', MODE_MATRIX: '终焉矩阵', MODE_WASTES: '冥歌海墟'}
MODE_KEYWORDS = {
    MODE_TOWER: ('深塔',),
    MODE_MATRIX: ('矩阵', '矩陣'),
    MODE_WASTES: ('海墟',),
}
WHEELCHAIR_KEYWORDS = ('轮椅', '輪椅', '高容错', '高容錯')
ADVANCED_KEYWORDS = ('椰果', '极限', '極限', '进阶', '進階')
FARM_KEYWORDS = ('4C', '4c', '速刷', '刷图', '单人刷', '刷声骸')

OVERRIDES_FILE = Path(__file__).with_name('axis_overrides.json')
WORKSHOP_CACHE = Path('cache') / 'endgame' / 'workshop_codes.json'

# 内置代码的标准队(压测工具 tools/char_fuzz.py 也用这份)。顺序无所谓, 号位见 NATIVE_POSITIONS
NATIVE_STANDARD_TEAMS = [
    'Aemeath,Denia,Chisa', 'Aemeath,Linnai,Mornye', 'Hiyuki,Lucilla,Suisui', 'Hiyuki,Lucilla,Chisa',
    'Cartethyia,Ciaccona,Chisa', 'Augusta,Iuno,ShoreKeeper', 'Galbrena,Lupa,Mornye', 'Hsin,Suoming,ShoreKeeper',
    'Cantarella,Mornye,Phrolova', 'Cantarella,Douling,Phrolova', 'Changli,Hiyuki,Jinhsi', 'Qingxiao,Denia,Mornye',
    'Carlotta,Zhezhi,Douling', 'Lucy,Rebecca,ShoreKeeper', 'Lucy,Rebecca,Verina', 'Lucy,Rebecca,Mornye',
    'Iuno,JingRan,ShoreKeeper', 'Changli,Lupa,Brant', 'Zani,Phoebe,Verina', 'Xigelika,Qiuyuan,ShoreKeeper',
    'Galbrena,Qiuyuan,ShoreKeeper', 'YangYangSp,Chisa,Suisui', 'Suoming,Sanhua,Verina', 'Cartethyia,Ciaccona,Rover',
    'Cartethyia,Ciaccona,Youhu', 'Hsin,Douling,Suisui', 'Hsin,Rover,Suisui', 'Hsin,Jinhsi,ShoreKeeper',
    'Changli,Jinhsi,Verina', 'Chixia,Hiyuki,Youhu', 'Douling,Lucy,Rebecca', 'Camellya,Sanhua,ShoreKeeper',
    'Jinhsi,Zhezhi,Verina', 'Jiyan,Mortefi,Verina', 'Encore,Sanhua,Baizhi', 'Roccia,Cantarella,Phrolova',
    'Aemeath,Anna,Mornye', 'Anna,Mornye,Suoming', 'Anna,Camellya,ShoreKeeper',  # 安娜打辅助
    'Anna,Lupa,Mornye', 'Anna,Sanhua,ShoreKeeper',  # 安娜自己当主C
]

# 标准队(主流正规阵容, 用户 12-11 要的): 一个主C有能用的标准队时, 换了人的下位替代队排在所有标准队后面。
# 和上面的「内置标准队」(内置代码适配过的队)不是一回事, 那张表里有替代队(绯炽釉、锁散维)。
# 按主C分组(漂泊者不算主C), 一个主C可以有几支; 表里没有的主C不分标准、替代(都当标准队), 没有主C的队也是。
# 漂泊者的形态按队友认(卡夏风是风主、赞菲光是光主)。
# 来源: 12-11 对照网上 3.8 版的配队分档(wuwawiki.com/teams 11-20 版; wuwabuild.com/best-teams 11-12 版, 照搬 prydwen),
# 每个主C取他排得最高的那一档里的队, 网上标了「估算」的不算; 弗坎莫、龙凤维、赞菲维、椿散维网上 3.8 没列, 用户说也算。没收的: 心今守(今汐的最好队, 但心按主C算 6 链会抢掉心锁莉)、
# 心的雷主队(心漂穗 / 心漂卜, 比心锁莉低一档)
STANDARD_LINEUPS = [
    'Hsin,Lily,Suoming', 'Hsin,Suoming,ShoreKeeper',  # 心锁莉 心锁守
    'Hiyuki,Lucilla,Suisui', 'Hiyuki,Lucilla,Chisa', 'Hiyuki,Linnai,Mornye',  # 绯洛穗 绯洛千 绯琳莫
    'YangYangSp,Chisa,Suisui', 'YangYangSp,Rebecca,Chisa', 'YangYangSp,Rebecca,Suisui',  # 玄千穗 玄丽千 玄丽穗
    'Qingxiao,Denia,Mornye', 'Qingxiao,Linnai,Mornye',  # 清达莫 清琳莫
    'JingRan,Iuno,ShoreKeeper',  # 景尤守
    'Aemeath,Linnai,Mornye', 'Aemeath,Denia,Chisa',  # 爱琳莫 爱达千
    'Aemeath,Anna,Mornye',  # 爱娜莫(12-22 照 4.0 安娜攻略加的, 下面的椿娜守一样)
    'Xigelika,Qiuyuan,ShoreKeeper', 'Xigelika,Qiuyuan,Ciaccona',  # 西仇守 西仇夏
    'Xigelika,Qiuyuan,Lily', 'Xigelika,Lucilla,Lily',  # 西仇莉 西洛莉
    'Luhesi,Denia,Mornye',  # 陆达莫
    'Cartethyia,Ciaccona,Chisa', 'Cartethyia,Ciaccona,Rover',  # 卡夏千 卡夏风
    'Augusta,Iuno,ShoreKeeper', 'Augusta,Mortefi,ShoreKeeper',  # 日月守 奥莫守
    'Galbrena,Lupa,Mornye', 'Galbrena,Qiuyuan,ShoreKeeper', 'Galbrena,Lupa,ShoreKeeper',  # 嘉露莫 嘉仇守 嘉露守
    'Galbrena,Lupa,Brant', 'Galbrena,Lucilla,Lily',  # 嘉露船 嘉洛莉
    'Phrolova,Cantarella,ShoreKeeper', 'Phrolova,Cantarella,Roccia', 'Phrolova,Cantarella,Qiuyuan',  # 弗坎守 弗坎洛 弗坎仇
    'Phrolova,Cantarella,Mornye',  # 弗坎莫
    'Lucy,Rebecca,Mornye',  # 露丽莫
    'Carlotta,Linnai,Mornye', 'Carlotta,Zhezhi,ShoreKeeper',  # 珂琳莫 珂折守
    'Zani,Phoebe,Rover', 'Zani,Phoebe,ShoreKeeper', 'Zani,Phoebe,Verina',  # 赞菲光 赞菲守 赞菲维
    'Changli,Lupa,Brant', 'Changli,Jinhsi,Verina',  # 长露船 龙凤维
    'Jiyan,Iuno,Ciaccona',  # 忌尤夏
    'Jinhsi,Zhezhi,Verina', 'Jinhsi,Zhezhi,ShoreKeeper',  # 今折维 今折守
    'Camellya,Linnai,Mornye', 'Camellya,Sanhua,ShoreKeeper', 'Camellya,Roccia,ShoreKeeper',  # 椿琳莫 椿散守 椿洛守
    'Camellya,Sanhua,Verina', 'Camellya,Anna,ShoreKeeper',  # 椿散维 椿娜守
    'Xiangliyao,Linnai,Mornye', 'Xiangliyao,Yinlin,Verina', 'Xiangliyao,Yinlin,ShoreKeeper',  # 相琳莫 相吟维 相吟守
    'Calcharo,Xiangliyao,ShoreKeeper',  # 卡相守
    'Encore,Lupa,Mornye', 'Lingyang,Linnai,Mornye', 'Lingyang,Zhezhi,ShoreKeeper', 'Chixia,Lupa,Brant',
    # 安露莫 凌琳莫 凌折守 炽露船
]

# 内置标准队开场谁在场(切人链的第一个, 见 docs/角色操作笔记.md「标准队切人链」); 没写的按 辅助→副C→主C
NATIVE_POSITIONS = {
    'Aemeath__Linnai__Mornye': ('Mornye', 'Linnai', 'Aemeath'),
    'Aemeath__Chisa__Denia': ('Chisa', 'Denia', 'Aemeath'),
    'Hiyuki__Lucilla__Suisui': ('Suisui', 'Lucilla', 'Hiyuki'),
    'Chisa__Hiyuki__Lucilla': ('Chisa', 'Lucilla', 'Hiyuki'),
    'Denia__Mornye__Qingxiao': ('Mornye', 'Denia', 'Qingxiao'),
    'Anna__Mornye__Suoming': ('Mornye', 'Anna', 'Suoming'),
    'Anna__Lupa__Mornye': ('Mornye', 'Lupa', 'Anna'),
    'Anna__Sanhua__ShoreKeeper': ('ShoreKeeper', 'Sanhua', 'Anna'),
}


@dataclass
class AxisEntry:
    members: tuple  # 类名, 按队伍键的顺序
    source: str
    kind: str
    name: str = ''
    author: str = ''
    version: str = ''
    description: str = ''
    modes: frozenset = frozenset()
    chain_reqs: dict = field(default_factory=dict)  # 硬性: 填了命座又不够就不用这份
    chain_samples: dict = field(default_factory=dict)  # 作者样本/推荐: 不够只扣分提示
    positions: tuple = ()  # 号位 1/2/3, 可能只认出前几个
    rover_form: Elements | None = None  # 队里有漂泊者时用哪个形态(雷主/风主…); None = 没漂泊者或没认出
    char_modes: dict = field(default_factory=dict)  # 说明里写明的模态 {类名: '电磁'}; 打的时候用 play_modes
    filename: str = ''
    timestamp: int = 0
    code: dict | None = None  # 工坊索引里的原条目, 下载用
    local_folder: str | None = None  # 本地有这份代码: 队伍目录或存档目录
    is_live: bool = False  # local_folder 是不是正在生效的队伍目录
    variant_id: str | None = None
    note: str = ''
    details: dict | None = None  # 新版导出窗口填的配置(悬停卡片用, 见 TeamDetails); 旧包 None

    @property
    def team_key(self):
        return get_team_key(self.members)

    @property
    def title(self):
        """说明第一行(见 description_title); 说明和包名都是空的拿队伍名。"""
        return description_title(self.description, self.name) or self.team_key

    @property
    def kind_label(self):
        return KIND_LABELS.get(self.kind, self.kind)

    @property
    def source_label(self):
        if self.source == SOURCE_WORKSHOP and self.local_folder:
            return '工坊(本地有)'
        return SOURCE_LABELS.get(self.source, self.source)

    @property
    def runs_custom_code(self):
        return self.source in (SOURCE_WORKSHOP, SOURCE_LOCAL)

    @property
    def play_modes(self):
        """打的时候双模态角色各用哪个模态 {类名: 模态}: 写明的(char_modes)照写的, 没写的按队友定
        (characters.MODE_RULES); 定不下来的不在里面(编队时不切)。"""
        return team_modes(self.members, self.char_modes, self.rover_form)

    def identity(self):
        """同一份代码的身份: 队伍 + 包名 + 作者 + 版本。包名本地是「Buling, Hsin, Suisui」, 导出到工坊变成
        「Buling_Hsin_Suisui」, 比的时候去掉标点空格、不分大小写。"""
        return self.team_key, name_key(self.name), name_key(self.author), self.version.strip()


def name_key(text):
    return re.sub(r'[\W_]+', '', str(text or '')).casefold()


def description_title(description, name=''):
    """说明第一行; 第一行只是「【使用说明】」这种抬头、下面直接是 1. 2. 条目时说明里没标题,
    拿包名里英文队名后面那段(「Phoebe_Rover_Zani - 4终夜3终夜循环」→「4终夜3终夜循环」); 说明是空的返回包名。"""
    description, name = str(description or ''), str(name or '')
    lines = [line.strip() for line in description.splitlines() if line.strip()]
    while lines and _HEADER_LINE.match(lines[0]):
        lines.pop(0)
    if lines and not _LIST_LINE.match(lines[0]):
        return lines[0]
    if description.strip():
        return _NAME_TEAM_PREFIX.sub('', name).strip() or '(说明没写标题)'
    return name


def version_key(version):
    return tuple(int(part) for part in re.findall(r'\d+', str(version or '')))


# ---------------- 从说明里读 ----------------

def parse_kind(name, description):
    """轴是哪一类。按「轴叫什么」判断, 越靠前的文字越算数:

    1. 名字 + 说明第一行写了 4C/速刷/刷声骸、说明里又没提深塔矩阵海墟 → 刷图(「绯雪单人刷声骸…轮椅轴」打本不用)
    2. 名字 + 第一行的标题部分(第一个逗号句号之前) → 3. 整个第一行: 轮椅 > 进阶椰果
    4. 第二三行写了轮椅也算轮椅(进阶不看: 后面常是配置说明、更新记录, 会提到别的轴)
    「心锁莉…同奏 5R 进阶轴，…可换回 1.0.3 轮椅版」这种第一行两样都有的, 按标题算进阶。
    """
    rows = [line.strip() for line in str(description or '').splitlines() if line.strip()]
    first = rows[0] if rows else ''
    name = str(name or '')
    head = f'{name}\n{first}'
    if any(word in head for word in FARM_KEYWORDS) and not parse_modes(description):
        return KIND_FARM
    title = f'{name}\n' + re.split(r'[，,。;；]', first, maxsplit=1)[0]
    for text, check_advanced in ((title, True), (head, True), ('\n'.join(rows[1:3]), False)):
        if any(word in text for word in WHEELCHAIR_KEYWORDS):
            return KIND_WHEELCHAIR
        # 「非椰果只打4R保下限」说的恰恰不是椰果
        if check_advanced and any(word in text.replace('非椰果', '') for word in ADVANCED_KEYWORDS):
            return KIND_ADVANCED
    return KIND_NORMAL


def parse_modes(text):
    text = str(text or '')
    return frozenset(mode for mode, words in MODE_KEYWORDS.items() if any(word in text for word in words))


def parse_rover_form(name, description, members):
    """队里有漂泊者时用哪个形态: 名字和说明里最早出现的「雷主/风主/光主/暗主」, 都没写按队友猜(心→雷主)。"""
    if ROVER not in members:
        return None
    text = f'{name or ""}\n{description or ""}'
    found = [(text.find(word), form) for form, words in ROVER_FORM_WORDS.items() for word in words if word in text]
    if found:
        return min(found)[1]
    for mate in members:
        if mate in ROVER_FORM_BY_TEAMMATE:
            return ROVER_FORM_BY_TEAMMATE[mate]
    return None


# 这两个人的模态名在说明里只会是在说模态(「电磁心一号位」「震谐爱弥斯」), 见到就算。别人的(霜渐、声骸、聚爆、集谐)
# 也是异常效应、声骸装备的叫法, 连着「模态」写的(「共鸣模态·霜渐」「集谐模态」)才算
_MODE_WORD_ENOUGH = ('Hsin', 'Aemeath')


def parse_char_modes(name, description, members):
    """队里双模态角色用哪个模态: 名字和说明里最早出现的那个模态名; 都没写的不放进结果(打的时候按队友定)。"""
    text = '\n'.join((str(name or ''), str(description or '')))
    result = {}
    for member in members:
        found = []
        for word in DUAL_MODES.get(member, ()):
            pattern = word if member in _MODE_WORD_ENOUGH else rf'模态\s*[·・•:：]?\s*{word}|{word}\s*模态'
            match = re.search(pattern, text)
            if match:
                found.append((match.start(), word))
        if found:
            result[member] = min(found)[1]
    return result


def rover_form_from_text(value):
    """校正表里的写法: 「ELECTRIC」或「雷主」-> Elements; 认不出 None。"""
    text = str(value or '').strip()
    form = Elements.__members__.get(text.upper())
    if form in ROVER_FORMS:
        return form
    return next((form for form, zh in ROVER_FORM_ZH.items() if zh == text), None)


_HEADER_LINE = re.compile(r'^(?:[【\[][^】\]]{1,10}[】\]]|(?:使用)?说明)\s*[:：]?$')
_LIST_LINE = re.compile(r'^\d+\s*[.、．)）]')
_NAME_TEAM_PREFIX = re.compile(r'^[A-Za-z_,:\s-]+')
_POS_RE = re.compile(r'([一二三123])\s*号位\s*(?:角色)?\s*[:：为是]?\s*')
_TOKEN_STOP = re.compile(r'[\s，,。、;；（()）【】!！?？0-9]')
_SLOT = {'一': 0, '1': 0, '二': 1, '2': 1, '三': 2, '3': 2}


def _member_at_end(text, members):
    """text 结尾是不是某个队员的名字(「坎特蕾拉一号位开」号位写在名字后面)。"""
    best, best_len = None, 0
    for name in members:
        info = char_info(name)
        for alias in (info.aliases if info else ()):
            if alias and text.endswith(alias) and len(alias) > best_len:
                best, best_len = name, len(alias)
    return best


def parse_positions(description, members):
    """「位置：一号位守岸人 二号位锁瞑 三号位心」→ ('ShoreKeeper', 'Suoming', 'Hsin')。

    认得: 一/二/三号位 或 1/2/3号位、后面跟冒号或「为」、多个候选用 / 隔开(取第一个认得的)、
    名字写在「一号位」前面(「菲比一号位开」)、简称(「一号位千 二号位达」)。认不全时只返回认得的前几位。
    """
    slots = {}
    text = str(description or '')
    for match in _POS_RE.finditer(text):
        slot = _SLOT[match.group(1)]
        if slot in slots:
            continue
        rest = text[match.end():match.end() + 16]
        stop = _TOKEN_STOP.search(rest)
        token = rest[:stop.start()] if stop else rest
        token = token.split('号位')[0].replace('必须', '')
        found = None
        for part in token.split('/'):
            found = match_member(part, members)
            if found:
                break
        if found is None:
            before = text[max(0, match.start() - 8):match.start()]
            found = _member_at_end(re.split(r'[\s，,。、;；（()）【】]', before)[-1], members)
        if found is not None and found not in slots.values():
            slots[slot] = found
    ordered = []
    for slot in range(3):
        if slot not in slots:
            break
        ordered.append(slots[slot])
    return tuple(ordered)


# 没写号位时谁先上: 「首发角色：菲比」「从奥古斯塔开打」「开局需要切到维里奈」「启动轴：弗洛洛 → 卜灵」
_OPENER_AFTER = (
    re.compile(r'首发(?:角色)?\s*[:：]\s*'),
    re.compile(r'开局(?:需要|要)?先?切(?:到|回)\s*'),
    re.compile(r'启动轴\s*[:：]?\s*'),
)
# 名字最多 5 个字, 紧跟着「开打」: 「循环轴每圈从守岸人变奏入场开始」说的不是开局
_OPENER_FROM = re.compile(r'从\s*([^\s，,。、;；（()）]{1,5}?)\s*(?:开打|开始|起手|开局|打起)')
# 「椿首发」「最好秧秧开局」「雷主先手」: 名字在前
_OPENER_BEFORE = re.compile(r'首发|开局|起手|先手')


def _member_before(text, members):
    """text 结尾的队员: 全名/别名, 再不行看最后一个字是不是单字简称(「最好秧秧开局」)。"""
    part = re.split(r'[\s，,。、;；:：（()）【】!！?？]', text)[-1]
    found = _member_at_end(part, members)
    if found is None and part:
        hits = [name for name in members if part[-1] in short_names(name)]
        found = hits[0] if len(hits) == 1 else None
    return found


def parse_opener(description, members):
    """说明里写的开局角色(取最早出现的那处); 认不出返回 None。号位写全了的用 parse_positions。"""
    text = str(description or '')
    found = []
    for pattern in _OPENER_AFTER:
        for match in pattern.finditer(text):
            name = match_member(text[match.end():match.end() + 8], members)
            if name is not None:
                found.append((match.start(), name))
                break
    for match in _OPENER_FROM.finditer(text):
        name = match_member(match.group(1), members)
        if name is not None:
            found.append((match.start(), name))
            break
    for match in _OPENER_BEFORE.finditer(text):
        name = _member_before(text[max(0, match.start() - 8):match.start()], members)
        if name is not None:
            found.append((match.start(), name))
            break
    return min(found)[1] if found else None


_HARD_PATTERNS = (
    re.compile(r'需\s*(\d)\s*链\s*([^\s，,。、;；（()）]+)'),  # 需2链绯雪
    re.compile(r'(?<!\d)(\d)\s*链(?:及)?以上\s*([^\s，,。、;；（()）]+?)\s*限定'),  # 1链及以上爱弥斯限定
    re.compile(r'(?<!\d)(\d)\s*链\s*([^\s，,。、;；（()）]+?)\s*限定'),  # 2链卡限定
    re.compile(r'[（(]\s*(\d)\s*链\s*([^\s，,。、;；（()）]+?)\s*[）)]'),  # 标题里的（2链心）
)
_NAME_MUST_RE = re.compile(r'([^\s，,。、;；（()）【】:：]{1,6})必须\s*(\d)\s*链')  # 尤诺必须6链
_RIGID_RE = re.compile(r'刚需((?:\d[^\d\s，,。、]{1,4})+)')  # 刚需2弗2维5奇幻
# 链数前面不许再挨着数字: 「130」「2025」里的数字不是链数
_PAIR_RE = re.compile(r'(?<!\d)(\d)([^\d\s，,。、/]{1,4})')
_SAMPLE_TRIPLE_RE = re.compile(r'(?<!\d)(\d)(\d)\s*([^\d\s，,。、/（()）]{1,5})')  # 样本 61心01锁20守: 链数 精炼 角色
_PLAIN_RE = re.compile(r'(?<!\d)(\d)\s*链\s*([^\s\d，,。、;；（()）]{1,5})')  # 2链绯雪130
_CHAIN_RE = re.compile(r'(?<!\d)(\d)\s*链')


def _last_member_before(text, members):
    """text 里最后提到的队员(全名/别名, 再不行用单字简称)。「三号位：维，最低适配 2 链」→ 维里奈。"""
    best, best_end = None, -1
    for name in members:
        info = char_info(name)
        names = list(info.aliases if info else ()) + list(short_names(name))
        for alias in names:
            end = text.rfind(alias)
            if end >= 0 and end + len(alias) > best_end:
                best, best_end = name, end + len(alias)
    return best


def _put(target, name, chain):
    chain = int(chain)
    # 共鸣链最多 6 链, 大于 6 的是把别的数字读进来了
    if name is not None and 0 <= chain <= 6:
        target[name] = max(target.get(name, 0), chain)


def parse_chain_requirements(description, members):
    """返回 (硬性要求, 作者样本)。都是 {类名: 链数}, 只收 >= 1 的(0 链没要求)。"""
    hard, soft = {}, {}
    text = str(description or '')
    for pattern in _HARD_PATTERNS:
        for chain, token in pattern.findall(text):
            _put(hard, match_member(token, members), chain)
    for token, chain in _NAME_MUST_RE.findall(text):
        _put(hard, match_member(token, members) or _member_at_end(token, members), chain)
    for group in _RIGID_RE.findall(text):
        for chain, token in _PAIR_RE.findall(group):
            _put(hard, match_member(token, members), chain)
    for line in text.splitlines():
        if '最低' in line and '适配' in line:
            # 「最低共鸣链适配：01心、21雷主、60卜灵」(链数+精炼+名字) 或「卜灵 0 链；弗洛洛 2 链」
            for chain, _refine, token in _SAMPLE_TRIPLE_RE.findall(line.split('适配', 1)[-1]):
                _put(hard, match_member(token, members), chain)
            for match in _CHAIN_RE.finditer(line):
                _put(hard, _last_member_before(line[:match.start()], members), match.group(1))
        elif '样本' in line:
            for chain, _refine, token in _SAMPLE_TRIPLE_RE.findall(line.split('样本', 1)[-1]):
                _put(soft, match_member(token, members), chain)
            for chain, token in _PLAIN_RE.findall(line):
                _put(soft, match_member(token, members), chain)
    first = next((line for line in text.splitlines() if line.strip()), '')
    for chain, token in _PLAIN_RE.findall(first):
        _put(soft, match_member(token, members), chain)
    hard = {name: chain for name, chain in hard.items() if chain >= 1}
    soft = {name: chain for name, chain in soft.items() if chain >= 1 and chain > hard.get(name, -1)}
    return hard, soft


def default_order(members, positions=()):
    """号位补全: 认出来的号位放前面, 其余按 辅助→副C→主C(开场多是辅助起手, 内置代码会自己切)。"""
    rank = {'Healer': 0, 'SubDps': 1, 'MainDps': 2}
    rest = [name for name in members if name not in positions]
    rest.sort(key=lambda name: (rank.get(str(getattr(char_info(name), 'role', '')), 3), name.casefold()))
    return tuple(positions) + tuple(rest)


# ---------------- 校正表 ----------------

def load_overrides(path=OVERRIDES_FILE):
    try:
        payload = json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        logger.warning(f'axis overrides unreadable: {path} {e}')
        return {}
    by_file = payload.get('by_file') if isinstance(payload, dict) else None
    return by_file if isinstance(by_file, dict) else {}


def _apply_override(entry, override):
    if not isinstance(override, dict):
        return entry
    changes = {}
    if override.get('kind') in KIND_LABELS:
        changes['kind'] = override['kind']
    if isinstance(override.get('modes'), list):
        changes['modes'] = frozenset(mode for mode in override['modes'] if mode in MODE_LABELS)
    for key in ('chain_reqs', 'chain_samples'):
        if isinstance(override.get(key), dict):
            changes[key] = {name: int(chain) for name, chain in override[key].items() if name in entry.members}
    if isinstance(override.get('positions'), list):
        changes['positions'] = tuple(name for name in override['positions'] if name in entry.members)
    if isinstance(override.get('note'), str):
        changes['note'] = override['note']
    if isinstance(override.get('char_modes'), dict):
        changes['char_modes'] = {name: mode for name, mode in override['char_modes'].items()
                                 if name in entry.members and mode in DUAL_MODES.get(name, ())}
    if ROVER in entry.members and rover_form_from_text(override.get('rover_form')) is not None:
        changes['rover_form'] = rover_form_from_text(override['rover_form'])
    if override.get('skip'):
        changes['kind'] = KIND_FARM
    return replace(entry, **changes) if changes else entry


# ---------------- 条目 ----------------

def _entry_from_text(members, source, name, author, version, description, details=None, **extra):
    """一份队伍代码 -> 条目。details 是新版导出窗口填的配置(场景/号位/样本/漂泊者形态), 有就以它为准,
    没有的(旧包)照旧从说明文字里认。"""
    members = tuple(normalize_team(members))
    from src.char.TeamDetails import SCENE_FARM, read_details, rover_form_element
    details = read_details({'details': details}, members) if details is not None else None
    hard, soft = parse_chain_requirements(description, members)
    kind = parse_kind(name, description)
    modes = parse_modes(description)
    rover_form = parse_rover_form(name, description, members)
    if details is not None:
        scenes = set(details['scenes'])
        modes = frozenset(scene for scene in scenes if scene in MODE_LABELS)
        if scenes == {SCENE_FARM}:
            kind = KIND_FARM
        elif kind == KIND_FARM:
            # 名字里带 4C 但作者勾了别的场景: 不算刷图
            kind = KIND_NORMAL
        positions = () if details['any_slot'] else tuple(member['char'] for member in details['members'])
        form = next((member.get('form') for member in details['members'] if member['char'] == ROVER), None)
        rover_form = rover_form_element(form) if form else rover_form
        soft = {member['char']: member['chain'] for member in details['members']
                if member['chain'] >= 1 and member['chain'] > hard.get(member['char'], -1)}
    else:
        positions = parse_positions(description, members)
        if not positions:
            opener = parse_opener(description, members)
            positions = (opener,) if opener else ()
    return AxisEntry(
        members=members,
        source=source,
        kind=kind,
        name=str(name or ''),
        author=str(author or ''),
        version=str(version or ''),
        description=str(description or ''),
        modes=modes,
        positions=positions,
        rover_form=rover_form,
        char_modes=parse_char_modes(name, description, members),
        chain_reqs=hard,
        chain_samples=soft,
        details=details,
        **extra,
    )


def workshop_entries(codes, overrides=None):
    """工坊索引(fetch_all_workshop_teams 的结果) -> 条目。队里有框架没登记的角色就跳过(加载不了)。"""
    overrides = load_overrides() if overrides is None else overrides
    entries = []
    for code in codes or ():
        if not isinstance(code, dict):
            continue
        raw_members = code.get('members') or str(code.get('team') or '').split(',')
        members = [class_from_display(member) for member in raw_members if str(member).strip()]
        if len(members) != 3 or any(member is None for member in members) or len(set(members)) != 3:
            continue
        filename = Path(str(code.get('filename') or '')).name
        try:
            timestamp = int(code.get('timestamp') or 0)
        except (TypeError, ValueError):
            timestamp = 0
        entry = _entry_from_text(members, SOURCE_WORKSHOP, code.get('name'), code.get('author'),
                                 code.get('version'), code.get('description'), details=code.get('details'),
                                 filename=filename, timestamp=timestamp, code=code)
        entries.append(_apply_override(entry, overrides.get(filename)))
    return entries


def _read_json(path):
    try:
        payload = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def local_entries():
    """本地正在生效的队伍代码 + 存档里的其它版本。只读文件, 不写 state.json(列存档的那套会顺手写)。"""
    entries = []
    for team in list_custom_teams():
        live = get_custom_team_folder(team)
        try:
            custom = team_runs_custom_code(team)
        except Exception as e:  # noqa: BLE001 读不了就当自定义代码, 交给配队去提示
            logger.warning(f'endgame: compare {team} with built in failed: {e}')
            custom = True
        if custom:
            manifest = _read_json(live / TEAM_MANIFEST_FILE)
            entries.append(_entry_from_text(team, SOURCE_LOCAL, manifest.get('name'), manifest.get('author'),
                                            manifest.get('version'), manifest.get('description'),
                                            details=manifest.get('details'),
                                            local_folder=str(live), is_live=True))
    for root in _variant_roots():
        try:
            team = normalize_team(root.name.split('__'))
        except ValueError:
            continue
        active = _read_json(root / 'state.json').get('active')
        live_exists = get_custom_team_folder(team).is_dir()
        for folder in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith('.')):
            # 生效那份在库里的同名副本只是上次收回时的旧样子, 以队伍目录为准
            if live_exists and folder.name == active:
                continue
            if not all((folder / f'{name}.py').is_file() for name in team):
                continue
            manifest = _read_json(folder / TEAM_MANIFEST_FILE)
            entries.append(_entry_from_text(team, SOURCE_LOCAL, manifest.get('name'), manifest.get('author'),
                                            manifest.get('version'), manifest.get('description'),
                                            details=manifest.get('details'),
                                            local_folder=str(folder), variant_id=folder.name))
    return entries


def _variant_roots():
    from ok.util.config import Config
    from src.char.TeamVariants import VARIANT_FOLDER
    try:
        root = Path(Config.config_folder) / VARIANT_FOLDER
        if not root.is_dir():
            return []
        return [path for path in root.iterdir() if path.is_dir()]
    except OSError as e:
        logger.warning(f'endgame: list team variants failed: {e}')
        return []


def native_entries():
    registered = {info['cls'].__name__ for info in char_dict.values()}
    entries = []
    for text in NATIVE_STANDARD_TEAMS:
        members = tuple(normalize_team(text.split(',')))
        if not all(name in registered for name in members):
            continue
        positions = NATIVE_POSITIONS.get(get_team_key(members), ())
        entries.append(AxisEntry(members=members, source=SOURCE_NATIVE, kind=KIND_NATIVE,
                                 name='内置代码', positions=tuple(positions),
                                 rover_form=parse_rover_form('', '', members),
                                 modes=frozenset(MODE_LABELS)))
    return entries


@lru_cache(maxsize=1)
def _standard_lineups():
    """STANDARD_LINEUPS -> {(队伍键, 漂泊者形态 或 None)}。"""
    result = set()
    for text in STANDARD_LINEUPS:
        members = tuple(normalize_team(text.split(',')))
        result.add((get_team_key(members), parse_rover_form('', '', members)))
    return frozenset(result)


def is_standard_lineup(members, rover_form=None):
    """这三个人(有漂泊者的看形态; 形态没认出就只看人)是不是标准队(STANDARD_LINEUPS)。"""
    key = get_team_key(members)
    if ROVER not in members:
        return (key, None) in _standard_lineups()
    if rover_form is None:
        return any(team == key for team, _form in _standard_lineups())
    return (key, rover_form) in _standard_lineups()


def merge_local_into_workshop(workshop, local):
    """同一份代码(队伍+名字+作者+版本)工坊和本地都有: 合成一条工坊条目, 记下本地在哪(生效的优先)。

    同作者同版本号的不同包(进入光明的绯洛穗 2链洛 / 0链洛 都叫 Hiyuki_Lucilla_Suisui 1.0.0)先按说明第一行(标题)
    各对各的本地目录; 标题对不上的(本地 team.json 的说明多半比工坊那份长)再按包名版本对, 只对还没被认走的。"""
    def best(entries):
        return next((entry for entry in entries if entry.is_live), entries[0])  # 生效的优先

    groups = {}  # (身份, 标题) → 本地几份(生效的和变体里同一份)
    for entry in local:
        groups.setdefault((entry.identity(), name_key(entry.title)), []).append(entry)
    found, claimed = {}, set()
    for index, entry in enumerate(workshop):  # 先按标题对
        key = (entry.identity(), name_key(entry.title))
        if key in groups:
            found[index] = best(groups[key])
            claimed.add(key)
    for index, entry in enumerate(workshop):  # 标题对不上的按包名版本对(同一身份没被认走的本地几份全算它的)
        if index in found:
            continue
        rest = [key for key in groups if key[0] == entry.identity() and key not in claimed]
        if rest:
            found[index] = best([local_entry for key in rest for local_entry in groups[key]])
            claimed.update(rest)
    merged = []
    for index, entry in enumerate(workshop):
        if index in found:
            local_entry = found[index]
            # 配置以工坊那份为准; 工坊索引里没有(旧索引)、本地 team.json 有的, 悬停卡片用本地的
            entry = replace(entry, local_folder=local_entry.local_folder, is_live=local_entry.is_live,
                            variant_id=local_entry.variant_id, details=entry.details or local_entry.details)
        merged.append(entry)
    rest = [entry for entry in local if (entry.identity(), name_key(entry.title)) not in claimed]
    return merged + rest


def build_catalog(workshop_codes=None, include_local=True, include_native=True, overrides=None):
    """全部候选(工坊 + 本地 + 内置), 刷图类也在里面, 由配队去筛。"""
    codes = load_cached_workshop_codes() if workshop_codes is None else workshop_codes
    workshop = workshop_entries(codes, overrides)
    local = local_entries() if include_local else []
    entries = merge_local_into_workshop(workshop, local)
    if include_native:
        entries += native_entries()
    return entries


# ---------------- 工坊索引缓存 ----------------

def load_cached_workshop_codes(path=WORKSHOP_CACHE):
    payload = _read_json_list(path)
    return [code for code in payload if isinstance(code, dict)]


def _read_json_list(path):
    try:
        payload = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    return payload if isinstance(payload, list) else []


def save_workshop_codes(codes, path=WORKSHOP_CACHE):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(list(codes), ensure_ascii=False), encoding='utf-8')
    temp.replace(path)


def refresh_workshop_codes(path=WORKSHOP_CACHE):
    """联网拉一次工坊索引并缓存(要联网, 放后台线程)。返回条数。"""
    from src.char.Workshop import fetch_all_workshop_teams
    codes = fetch_all_workshop_teams()
    save_workshop_codes(codes, path)
    return len(codes)


def workshop_cache_stamp(path=WORKSHOP_CACHE):
    """工坊索引缓存的修改时间(纳秒), 还没拉过是 None。角色代码页打开工坊也会更新缓存, 自动打本回到页面时比这个决定要不要重读目录。"""
    try:
        return Path(path).stat().st_mtime_ns
    except OSError:
        return None


def workshop_details(team, name, author, version, codes=None, description=None):
    """工坊索引(默认读缓存)里同一份代码(队伍 + 包名 + 作者 + 版本, 跟合并本地和工坊时一样比)的配置; 找不到或那份没配置 None。
    给了说明(本地 team.json 的): 同作者同版本号有好几个包时先挑说明第一行一样的(进入光明的绯洛穗 2链洛 / 0链洛)。"""
    version = str(version or '').strip()
    if not version:
        return None
    try:
        key = (get_team_key(normalize_team(team)), name_key(name), name_key(author), version)
    except ValueError:
        return None
    codes = load_cached_workshop_codes() if codes is None else codes
    found = [entry for entry in workshop_entries(codes, overrides={})
             if entry.details is not None and entry.identity() == key]
    if description is not None:
        title = name_key(description_title(description, name))
        found.sort(key=lambda entry: name_key(entry.title) != title)  # 标题一样的排前面, 其余照原来的顺序
    return found[0].details if found else None


def manifest_details(team, manifest, codes=None):
    """本地 team.json 的配置; 没存的(新版导出窗口出来之前导入、导出的)借工坊里同一份代码的。都没有 None。"""
    from src.char.TeamDetails import read_details
    if not isinstance(manifest, dict):
        return None
    details = read_details(manifest, list(normalize_team(team)))
    if details is not None:
        return details
    return workshop_details(team, manifest.get('name'), manifest.get('author'), manifest.get('version'), codes,
                            description=manifest.get('description') or '')

