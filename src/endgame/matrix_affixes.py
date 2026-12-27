"""奇点扩张每只怪身上的词条, 拆成「这队打这只怪伤害乘多少」(matrix_model.affinity 用; 没读到词条的怪照推荐体系算)。

词条在编队页怪名下面「危机演进」那排(基础特性 / 危机演进·X / 危机应对·乘胜追击), 点开是说明; 每期换怪、换词条,
所以每期在游戏里读一次(MatrixTask.read_affixes), 存进学习文件。12-20 实机读的这期:
- 飞廉之猩 危机演进·破枷之怒: 受到伤害降低 20%; 被谐度破坏时受到伤害提升 12.5%, 持续到战斗结束, 可叠加 4 层
- 达妮娅 基础特性: 受到所有类型的异常效应伤害最终提升 25%; 受到【霜结】后受到的最终伤害提升 30%, 持续 15 秒
- 无冠者 危机演进·战争艺术: 共鸣者响应同奏时, 该共鸣者 30 秒内对它造成的伤害最终提升 40%
- 辛吉勒姆 基础特性: 声骸技能命中时附加一层【迷航】(最多 5 层, 同名声骸只算一次), 每层受到的最终伤害提升 10%,
  满 5 层再提升 30%; 危机演进·壁垒协议: 受到伤害最终降低 25%
- 矩阵奇藏: 全属性抗性相同, 伤害按 1.1 倍算分, 击败 +1000(matrix_model.CHEST_SCORE / CHEST_BONUS 算, 这里没有效果)
- 每只都有的 危机应对·乘胜追击: 击败后全队免伤、不被打断 15 秒(不加伤害, 不点开读)

拆法和增幅卡一样(matrix_cards.parse_sentence: 条件 + 加给谁 + 哪类伤害 + 提升多少), 多认几种只有怪身上才有的写法:
「受到伤害(最终)降低 X%」(谁打都一样), 「被谐度破坏时」(队里有人附加偏移), 「受到【霜结】后」(队里有人上霜渐),
声骸叠层(同名声骸只算一次: 三个人各一个主声骸, 叠到 ECHO_STACKS 层)。
12-20 拿这期 86 局自动打的记录回放: 比「推荐体系对上一律 x1.3」, 1 万分以上的局估分误差 0.170 -> 0.158,
按分加权 0.164 -> 0.161; 3000 分以下的弱队略差(它们差在倒人、轴乱, 和词条无关)。
"""
import re
from dataclasses import dataclass

from src.endgame.damage_profile import FROST, team_damage
from src.endgame.matrix_cards import _AMOUNT_RE, coverage, normalize, parse_sentence

SKIP_TITLES = ('乘胜追击',)  # 每只怪都有的「击败后全队免伤 15 秒」: 不加伤害, 不用点开读
ECHO_STACKS = 3  # 声骸叠层、同名声骸只算一次: 一队三个人各带一个主声骸
STATE_ANOMALY = {'霜结': FROST}  # 「受到【霜结】后」: 怪身上这个状态是哪种异常效应打出来的

_TAKEN_RE = re.compile(r'受到(?:的)?(?:所有)?(?:最终)?伤害(?:最终)?降低(\d{1,2}(?:\.\d{1,2})?)%')
_LAYER_RE = re.compile(r'声骸技能命中.*?附加一层(\w+?)，(?:最多|最大)可?叠加(\d{1,2})层')
_PER_LAYER_RE = re.compile(r'^每层(\w+?)使')
_FULL_LAYER_RE = re.compile(r'^(\w+?)达到(\d{1,2})层时')
# 只有怪身上才有的条件, 换成增幅卡的说法再拆(matrix_cards 认的条件)
_REWRITES = (
    (re.compile(r'被(?:谐度破坏|谐度偏移)(?:时|后)'), lambda match: '敌人处于谐度偏移状态时'),
    (re.compile(r'受到(%s)(?:时|后)' % '|'.join(STATE_ANOMALY)),
     lambda match: f'敌人拥有{STATE_ANOMALY[match[1]]}效应时'),
)


@dataclass(frozen=True)
class Affix:
    """一只怪的词条拆出来的: taken 谁打都乘的(受到伤害降低 20% -> 0.8); stacked 谁打都有的叠层加成(叠到一般的层数一共
    加多少); effects 对上条件才有的(matrix_cards.Effect); unknown 认不出的条件(原文, 按一半的时间生效算)。"""
    taken: float = 1.0
    stacked: float = 0.0
    effects: tuple = ()
    unknown: tuple = ()

    def describe(self):
        parts = []
        if abs(self.taken - 1) > 1e-6:
            parts.append(f'受伤x{self.taken:.2f}')
        if self.stacked:
            parts.append(f'叠层 全队全部伤害+{self.stacked * 100:.0f}%')
        parts += [effect.describe() for effect in self.effects]
        return '; '.join(parts) or '不加减伤害'


def _rewrite(sentence):
    for pattern, replace in _REWRITES:
        sentence = pattern.sub(replace, sentence)
    return sentence


def parse_affix(texts):
    """这只怪几个词条的说明(OCR 读的, 一条一段) -> Affix。"""
    taken, stacked, effects, unknown = 1.0, 0.0, [], []
    layers = {}  # 叠层的名字 -> 一般叠到几层
    for text in texts or ():
        for sentence in normalize(text).split('。'):
            if not sentence:
                continue
            for match in _TAKEN_RE.finditer(sentence):
                taken *= 1 - float(match[1]) / 100
            layer = _LAYER_RE.search(sentence)
            if layer:
                most = int(layer[2])
                layers[layer[1]] = min(most, ECHO_STACKS) if '同名' in sentence else most
                continue
            per, full = _PER_LAYER_RE.search(sentence), _FULL_LAYER_RE.search(sentence)
            amount = _AMOUNT_RE.search(sentence)
            if per and per[1] in layers:
                stacked += float(amount[1]) / 100 * layers[per[1]] if amount else 0.0
                continue
            if full and full[1] in layers:
                if amount and layers[full[1]] >= int(full[2]):
                    stacked += float(amount[1]) / 100
                continue
            found, missed = parse_sentence(_rewrite(sentence))
            effects += found
            unknown += missed
    return Affix(taken, stacked, tuple(effects), tuple(unknown))


def affix_gain(affix, team):
    """这队(damage_profile.TeamDamage)打这只怪伤害乘多少。"""
    return affix.taken * (1 + affix.stacked + sum(effect.amount * coverage(effect, team) for effect in affix.effects))


def team_affix_gain(affix, members, rover_form=None, modes=None, lead=None):
    return affix_gain(affix, team_damage(members, rover_form, modes, lead))


def chip_titles(texts):
    """编队页「危机演进」那排 OCR 读到的字 -> 要点开读的词条名(按读到的顺序; 乘胜追击不读)。
    词条前面的图标会读成「、」「父」这种字(12-20 实机「、危机演进破枷之怒」), 从「危机」「基础」起算。"""
    out = []
    for text in texts:
        title = re.sub(r'[，。、\W_]', '', normalize(text))
        start = re.search(r'危机|基础', title)
        title = title[start.start():] if start else title
        header = title in ('危机演进', '危机应对') or title.startswith('推荐')  # 这排上下的小标题, 不是词条
        if re.search(r'特性|危机', title) and not header and not any(skip in title for skip in SKIP_TITLES):
            out.append(title)
    return out
