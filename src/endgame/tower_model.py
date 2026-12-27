"""全自动分析的深塔挑队(用户 12-17 定的规矩):
主C不逆怪的抗性 → 主C命座高的先上, 满链最好 → 命座一样挑新角色; 深境干扰只有主C 0 链的队要认真看, 链越高越无所谓。
疲劳是每个人的, 打一层扣一次, 所以要打的层放在一起排(assign), 不是一层层挑最好的。

一支队打一层值多少(TeamFit.value), 单位 = 主C一链:
  + 主C几链(Candidate.core_chain: 四星、常驻五星、漂泊者当主C 算 0 链)
  - 逆抗性(主C和怪同属性, 怪抗自己的属性): 有一半以上的怪抗他就扣 RESISTED, 比满链和 0 链差得还多; 只有个别怪抗的少扣
  + 深境干扰让这队多打多少(tower_buffs.floor_gain): 多 20% 算一链, 再乘 buff_weight(0 链全算, 满链只剩一成: 几支
    满链队都要上的时候, 各去各吃得到干扰的层)
  + 主C越新越高, 最多 NEWEST(不到一链)
  - 下位替代队、内置代码打的、按定位凑的各扣一点(SUBSTITUTE_COST、KIND_COST); 剩下的照配队原来的分(轮椅轴先上那些)
  - 用了别的主C也等着用的队友扣一丁点(SHARED_COST): 两支差不多时留着守岸人、莫宁这种谁都要的, 打输了还有队换
每层再乘分量(floor_weight): 深境之塔最难, 层越高越重; 残响、回音之塔按扣的疲劳。加起来最高的排法就是要的。
"""
import math
from functools import cached_property

from src.endgame.axis_catalog import KIND_ADVANCED, KIND_FILL, KIND_GENERIC, KIND_NATIVE, KIND_OWN
from src.endgame.characters import ELEMENT_ZH, member_zh, team_modes
from src.endgame.damage_profile import team_damage
from src.endgame.matrix_model import lead_of
from src.endgame.planner import (
    CORE_CHAIN_WEIGHT, MAKESHIFT_KINDS, STANDARD_WEIGHT, TOWER_MIDDLE, _rank_key, member_profile, release_rank,
    slot_id,
)
from src.endgame.tower_buffs import floor_gain, parse_buffs

RESISTED = 8.0
NEWEST = 0.9
FULL_CHAIN = 6
FULL_CHAIN_BUFF = 0.1  # 主C满链时深境干扰只算这么多
BUFF_CHAIN = math.log(1.2)  # 多打 20% 顶一链(大约就是每加一链多打的, 见 matrix_model.CHAIN_FACTORS)
SIDE_RESIST = 0.6 / 0.9  # 怪抗自己的属性 40%, 别的 10%: 队友和怪同属性时他打的伤害剩这么多
SUBSTITUTE_COST = 1.5
KIND_COST = {KIND_ADVANCED: 0.1, KIND_NATIVE: 0.4, KIND_OWN: 1.2, KIND_GENERIC: 3.3, KIND_FILL: 5.0}
SHARED_COST = 0.01  # 队友每有一个别的主C的标准队要他
FILLED = 30.0  # 排上一支队就加这么多: 先把层排满
SWAP_MARGIN = 0.5  # 按定位凑的要比现成的队强这么多才换
SEARCH_BUDGET = 3000  # 最多试这么多步(6 层试得完), 超了用试过的里最好的, 再由 _improve 换到更好


def buff_weight(chain):
    return 1 - (1 - FULL_CHAIN_BUFF) * min(max(chain, 0), FULL_CHAIN) / FULL_CHAIN


def floor_weight(floor):
    return 1 + 0.05 * floor.floor if floor.tower == TOWER_MIDDLE else floor.cost / 5


def resisted_share(effect, element):
    """这层有几成的怪抗这个属性(没读到这层 0)。"""
    enemies = effect.enemies if effect is not None else ()
    if not enemies or element is None:
        return 0.0
    return sum(enemy.element == element for enemy in enemies) / len(enemies)


class TeamFit:
    """一支队在各层值多少。几个主C的队看命座高的那个(要 roster)。"""
    shared = 0  # 队友一共有几个别的主C的标准队要(assign 里算)

    def __init__(self, candidate, roster=None):
        form = candidate.entry.rover_form
        self.candidate = candidate
        self.lead = lead_of(candidate.members, roster, form)
        self.element = member_profile(self.lead, form)[1] if self.lead else None

    @cached_property
    def base(self):
        """和打哪层没关系的那部分。"""
        candidate, kind = self.candidate, self.candidate.entry.kind
        rest = candidate.score - CORE_CHAIN_WEIGHT * candidate.core_chain - STANDARD_WEIGHT * candidate.standard
        value = candidate.core_chain + rest / CORE_CHAIN_WEIGHT - KIND_COST.get(kind, 0.0) - SHARED_COST * self.shared
        if not candidate.standard and kind not in MAKESHIFT_KINDS:
            value -= SUBSTITUTE_COST
        return value + (NEWEST * release_rank().get(self.lead, 0.0) if self.lead else 0.0)

    @cached_property
    def damage(self):
        """这队的伤害构成(双模态的人按这支队用的模态)。"""
        entry, order = self.candidate.entry, self.candidate.order or self.candidate.members
        return team_damage(order, entry.rover_form, team_modes(order, entry.play_modes, entry.rover_form), self.lead)

    def buff(self, effect):
        """这层的深境干扰让这队的伤害乘多少。"""
        return floor_gain(parse_buffs(effect.text), self.damage)

    def gain(self, effect):
        """干扰再算上和怪同属性的队友(主C逆抗性另外扣, 不在这里算)。"""
        side = sum(member.weight * resisted_share(effect, member.element)
                   for member in self.damage.members if not member.lead)
        return self.buff(effect) * (1 - side * (1 - SIDE_RESIST))

    def value(self, effect):
        if effect is None:
            return self.base
        share = resisted_share(effect, self.element)
        return (self.base + buff_weight(self.candidate.core_chain) * math.log(self.gain(effect)) / BUFF_CHAIN
                - RESISTED * min(1.0, 2 * share))

    def describe(self, effect):
        """日志用:「主C 心 6 链, 不逆抗性, 干扰让伤害 x1.19」。"""
        lead = member_zh(self.lead, self.candidate.entry.rover_form) if self.lead else ''
        parts = [f'主C {lead} {self.candidate.core_chain} 链' if lead else '没有主C']
        if effect is not None:
            if effect.enemies:
                share, zh = resisted_share(effect, self.element), ELEMENT_ZH.get(self.element, '')
                parts.append('不逆抗性' if not share else f'怪抗{zh}' if share > 0.5 else f'有的怪抗{zh}')
            parts.append(f'干扰让伤害 x{self.buff(effect):.2f}')
        return ', '.join(parts)


class Fatigue:
    """每人还剩几点疲劳, 排上一队扣一次。held: {TowerFloor: 这层现在的记录是谁打的}, 他们重打自己那层不再扣
    (12-17 实机: 编队页上他们的卡只写一个数、没有箭头, 剩 0 点也选得上、打得了)。"""

    def __init__(self, left, held=None):
        self.left, self.held = dict(left), held or {}

    def affords(self, fit, floor):
        left, held = self.left, self.held.get(floor, ())
        return all(left.get(name, 0) >= floor.cost or name in held for name in fit.candidate.members)

    def spend(self, fit, floor, times=1):
        """这队打 floor 扣的疲劳记上; times=-1 还回去。"""
        held = self.held.get(floor, ())
        for name in fit.candidate.members:
            if name not in held:
                self.left[name] = self.left.get(name, 0) - times * floor.cost

    def overdrawn(self, fits):
        return any(self.left.get(name, 0) < 0 for fit in fits for name in fit.candidate.members)


def assign(candidates, floors, left, effects=None, roster=None, held=None, budget=SEARCH_BUDGET):
    """给要打的层排队 {TowerFloor: Candidate}(排不上的不在里面)。candidates: 每队一份; left: {类名: 剩几点疲劳}(不改);
    effects: {slot_id: FloorEffect}; held: {TowerFloor: 这层现在的记录是谁打的}。
    先在有轴的队、内置标准队里排, 再看按定位凑的能不能补上空着的、逆抗性的。"""
    effects, fatigue = effects or {}, Fatigue(left, held)
    fits = [TeamFit(item, roster) for item in candidates]
    wanted = {}  # 谁 -> 哪几个主C的标准队要他
    for fit in fits:
        if fit.candidate.standard:
            for name in fit.candidate.members:
                wanted.setdefault(name, set()).add(fit.lead)
    for fit in fits:
        fit.shared = sum(len(wanted.get(name, set()) - {fit.lead})
                         for name in fit.candidate.members if name != fit.lead)
    specials = [fit for fit in fits if fit.candidate.entry.kind != KIND_GENERIC]
    generics = sorted((fit for fit in fits if fit.candidate.entry.kind == KIND_GENERIC),
                      key=lambda fit: fit.base, reverse=True)
    order = sorted(floors, key=lambda floor: (-floor_weight(floor), floor.key))
    table = []
    for floor in order:
        effect = effects.get(slot_id(floor.key))
        rows = [(floor_weight(floor) * (FILLED + fit.value(effect)), fit)
                for fit in specials if fatigue.affords(fit, floor)]
        rows.sort(key=lambda row: (row[0], _rank_key(row[1].candidate)), reverse=True)
        table.append(rows)
    chosen = _search(order, table, fatigue, budget)
    for floor, fit in chosen.items():
        fatigue.spend(fit, floor)
    _improve(order, table, chosen, fatigue)
    for floor in order:
        _try_generic(floor, effects.get(slot_id(floor.key)), chosen, generics, fatigue)
    return {floor: fit.candidate for floor, fit in chosen.items()}


def _search(order, table, fatigue, budget):
    """从最重的层往下试: 每层按分从高到低挑还用得起的队, 剩下的层就算全用各自最好的也超不过现在最好的就不往下试。"""
    best_value, best, steps = -1.0, {}, 0
    chosen = {}

    def bound(start):
        total = 0.0
        for floor, rows in zip(order[start:], table[start:]):
            total += next((value for value, fit in rows if fatigue.affords(fit, floor)), 0.0)
        return total

    def search(index, value):
        nonlocal best_value, best, steps
        steps += 1
        if index == len(order):
            if value > best_value + 1e-9:
                best_value, best = value, dict(chosen)
            return
        floor, rest = order[index], bound(index + 1)
        for gain, fit in table[index]:
            if steps > budget or value + gain + rest <= best_value + 1e-9:
                return
            if not fatigue.affords(fit, floor):
                continue
            fatigue.spend(fit, floor)
            chosen[floor] = fit
            search(index + 1, value + gain)
            del chosen[floor]
            fatigue.spend(fit, floor, -1)
        if value + rest > best_value + 1e-9:  # 这层空着
            search(index + 1, value)

    search(0, 0.0)
    return best


def _improve(order, table, chosen, fatigue):
    """层多的时候 _search 试不完: 再看每层能不能换支更好的、两层的队对换一下会不会更好, 换到没有为止。"""
    gains = [{id(fit): gain for gain, fit in rows} for rows in table]

    def change(moves):
        """moves = [(第几层, 换成哪队), …]: 更好、疲劳也够就换上。返回换没换。"""
        old = [(index, chosen.get(order[index])) for index, _fit in moves]
        if any(id(fit) not in gains[index] for index, fit in moves):
            return False
        if sum(gains[index][id(fit)] for index, fit in moves) \
                <= sum(gains[index][id(fit)] for index, fit in old if fit is not None) + 1e-9:
            return False
        for index, fit in old:
            if fit is not None:
                fatigue.spend(fit, order[index], -1)
        for index, fit in moves:
            fatigue.spend(fit, order[index])
        if not fatigue.overdrawn(fit for _index, fit in moves):
            chosen.update((order[index], fit) for index, fit in moves)
            return True
        for index, fit in moves:
            fatigue.spend(fit, order[index], -1)
        for index, fit in old:
            if fit is not None:
                fatigue.spend(fit, order[index])
        return False

    changed = True
    while changed:
        changed = False
        for index, rows in enumerate(table):
            now = gains[index].get(id(chosen.get(order[index])), 0.0)
            for gain, fit in rows:
                if gain <= now:
                    break
                if change([(index, fit)]):
                    changed = True
                    break
            for other in range(index):
                mine, theirs = chosen.get(order[index]), chosen.get(order[other])
                if mine is not None and theirs is not None and mine is not theirs:
                    changed |= change([(index, theirs), (other, mine)])


def _try_generic(floor, effect, chosen, generics, fatigue):
    """这层空着、或者按定位凑的明显更好(现在这队逆抗性、主C链低): 换成凑的。每个主C只看分最高的那支。"""
    current = chosen.get(floor)
    limit = None
    if current is not None:
        limit = current.value(effect) + SWAP_MARGIN
        fatigue.spend(current, floor, -1)
    best, seen = None, set()
    for fit in generics:
        if fit.lead in seen or not fatigue.affords(fit, floor):
            continue
        seen.add(fit.lead)
        value = fit.value(effect)
        if limit is None or value > limit:
            best, limit = fit, value
    if best is not None:
        chosen[floor] = current = best
    if current is not None:
        fatigue.spend(current, floor)
