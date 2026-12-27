"""角色库: 玩家每个角色几链、漂泊者几种形态、打本用谁; 深塔 / 矩阵 / 海墟共用一份。

存在 configs/endgame_roster.json, 是玩家自己的数据, 不进版本库:
    {"version": 4,
     "owned": {"Hsin": {"chain": 2}, "Verina": {"chain": null}},  用谁和几链(就是第 2 版的格式, 老版本读得懂)
     "rover_forms": {"ELECTRIC": {"chain": 2}, "SPECTRO": {"chain": null}},
     "chains": {"Hsin": 2, "Camellya": 1},  记着的共鸣链(命座): 没勾的人也留着, 再勾上不用重填; 不知道的不存
     "rover_chains": {"ELECTRIC": 2}}

用谁、命座三个玩法共用(用户 12-09 定的: 用人这块只是角色和链度, 不必每个本重新选); 每个本具体上哪队在配队表里挑。
12-09 下午的第 3 版按玩法分开勾过(modes{玩法}{members, rover_forms}), 读进来是三个本勾的人合起来,
也就是第 3 版顶层写的 owned / rover_forms; 第 1、2 版照它的 owned / rover_forms。

只在「自动打本」页里手动勾 / 填命座。不做游戏内识别: 命座还是得手填, 不能一键认全不如不认。
命座不填(None)= 不知道, 配队时只提示不排除。

漂泊者的四种形态(光主/风主/暗主/雷主)分开记: 各有各的共鸣链、各配各的轴; 剧情都会给, 默认四种都用。
配队时还是按同一个人算(深塔共用疲劳、矩阵不能同时上两队), 以游戏内为准。
第 1 版文件没有 rover_forms, 读进来按四种都有; 当时给漂泊者填的链数(没分形态)四种形态都先用它, 不对的在页面上改。
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

from ok import Logger

from src.char.BaseChar import Elements
from src.endgame.characters import ROVER, ROVER_FORMS, all_characters

logger = Logger.get_logger(__name__)

ROSTER_FILE = 'endgame_roster.json'
ROSTER_VERSION = 4
SINGLE_VERSION = 2  # 只有 owned / rover_forms 的格式(Roster.to_json)
MAX_CHAIN = 6


def default_roster_path():
    from ok.util.config import Config
    return Path(Config.config_folder) / ROSTER_FILE


def _clean_chain(value):
    if value is None or value == '':
        return None
    try:
        chain = int(value)
    except (TypeError, ValueError):
        return None
    return min(max(chain, 0), MAX_CHAIN)


def _all_rover_forms():
    return {form: {'chain': None} for form in ROVER_FORMS}


def _form_from_key(key):
    form = Elements.__members__.get(str(key).upper())
    return form if form in ROVER_FORMS else None


@dataclass
class Roster:
    """用的人和他们几链(RosterBook.roster 给的); 配队只看这个。"""
    owned: dict = field(default_factory=dict)  # 类名 -> {'chain': int | None}; 漂泊者不在这里
    rover_forms: dict = field(default_factory=_all_rover_forms)  # Elements -> {'chain': int | None}

    def has(self, class_name, rover_form=None):
        """有没有这个人; 漂泊者给了形态就看那个形态, 没给就看有没有任何一种。"""
        if class_name == ROVER:
            return rover_form in self.rover_forms if rover_form is not None else bool(self.rover_forms)
        return class_name in self.owned

    def chain(self, class_name, rover_form=None):
        """几链; None = 不知道(漂泊者不说是哪个形态也算不知道)。"""
        if class_name == ROVER:
            entry = self.rover_forms.get(rover_form) if rover_form is not None else None
        else:
            entry = self.owned.get(class_name)
        return entry.get('chain') if entry else None

    def owned_classes(self):
        return set(self.owned) | ({ROVER} if self.rover_forms else set())

    def owned_rover_forms(self):
        return [form for form in ROVER_FORMS if form in self.rover_forms]

    def set_owned(self, class_name, owned=True):
        if class_name == ROVER:
            for form in ROVER_FORMS:
                self.set_rover_form(form, owned)
        elif owned:
            self.owned.setdefault(class_name, {'chain': None})
        else:
            self.owned.pop(class_name, None)

    def set_chain(self, class_name, chain, rover_form=None):
        """填命座顺带算拥有; 传 None 表示不知道。漂泊者要说是哪个形态。"""
        if class_name == ROVER:
            if rover_form not in ROVER_FORMS:
                raise ValueError('漂泊者的共鸣链按形态记, 要给 rover_form')
            self.rover_forms.setdefault(rover_form, {'chain': None})['chain'] = _clean_chain(chain)
            return
        self.owned.setdefault(class_name, {'chain': None})['chain'] = _clean_chain(chain)

    def set_rover_form(self, form, owned=True):
        if form not in ROVER_FORMS:
            raise ValueError(f'漂泊者没有这个形态: {form}')
        if owned:
            self.rover_forms.setdefault(form, {'chain': None})
        else:
            self.rover_forms.pop(form, None)

    def to_json(self):
        return {
            'version': SINGLE_VERSION,
            'owned': {name: {'chain': entry.get('chain')} for name, entry in sorted(self.owned.items())},
            'rover_forms': {form.name: {'chain': self.rover_forms[form].get('chain')}
                            for form in ROVER_FORMS if form in self.rover_forms},
        }

    @classmethod
    def from_json(cls, payload):
        roster = cls()
        if not isinstance(payload, dict):
            return roster
        known = all_characters()
        owned = payload.get('owned')
        old_rover_chain = None
        if isinstance(owned, dict):
            for name, entry in owned.items():
                chain = entry.get('chain') if isinstance(entry, dict) else None
                if name == ROVER:  # 第 1 版没分形态
                    old_rover_chain = _clean_chain(chain)
                    continue
                # 框架里删掉/改名的角色不认, 免得配出加载不了的队
                if name not in known:
                    continue
                roster.owned[name] = {'chain': _clean_chain(chain)}
        forms = payload.get('rover_forms')
        if not isinstance(forms, dict):
            for entry in roster.rover_forms.values():
                entry['chain'] = old_rover_chain
        else:
            roster.rover_forms = {}
            for key, entry in forms.items():
                form = _form_from_key(key)
                if form is not None:
                    chain = entry.get('chain') if isinstance(entry, dict) else None
                    roster.rover_forms[form] = {'chain': _clean_chain(chain)}
        return roster


@dataclass
class RosterBook:
    """整份角色库(三个玩法共用): 用谁 + 几链; 没勾的人命座也记着, 再勾上还在。配队、打本用 roster() 拿 Roster。"""
    chains: dict = field(default_factory=dict)  # 类名 -> 几链; 不知道的不存
    rover_chains: dict = field(default_factory=dict)  # Elements -> 几链
    members: set = field(default_factory=set)  # 用的人(类名); 漂泊者不在这里
    rover_forms: set = field(default_factory=lambda: set(ROVER_FORMS))  # 用的漂泊者形态

    def roster(self):
        return Roster(owned={name: {'chain': self.chains.get(name)} for name in sorted(self.members)},
                      rover_forms={form: {'chain': self.rover_chains.get(form)}
                                   for form in ROVER_FORMS if form in self.rover_forms})

    def uses(self, class_name, rover_form=None):
        """用不用这个人; 漂泊者给了形态就看那个形态, 没给就看用不用任何一种。"""
        if class_name == ROVER:
            return rover_form in self.rover_forms if rover_form is not None else bool(self.rover_forms)
        return class_name in self.members

    def set_used(self, class_name, used=True):
        """只改用不用, 命座留着。漂泊者不给形态 = 四种一起。"""
        if class_name == ROVER:
            for form in ROVER_FORMS:
                self.set_rover_used(form, used)
        elif used:
            self.members.add(class_name)
        else:
            self.members.discard(class_name)

    def set_rover_used(self, form, used=True):
        if form not in ROVER_FORMS:
            raise ValueError(f'漂泊者没有这个形态: {form}')
        if used:
            self.rover_forms.add(form)
        else:
            self.rover_forms.discard(form)

    def chain(self, class_name, rover_form=None):
        """几链; None = 不知道(漂泊者不说是哪个形态也算不知道)。"""
        if class_name == ROVER:
            return self.rover_chains.get(rover_form) if rover_form is not None else None
        return self.chains.get(class_name)

    def set_chain(self, class_name, chain, rover_form=None):
        """传 None 表示不知道。漂泊者要说是哪个形态。只记链数, 不动用不用。"""
        chain = _clean_chain(chain)
        if class_name == ROVER:
            if rover_form not in ROVER_FORMS:
                raise ValueError('漂泊者的共鸣链按形态记, 要给 rover_form')
            target, key = self.rover_chains, rover_form
        else:
            target, key = self.chains, class_name
        if chain is None:
            target.pop(key, None)
        else:
            target[key] = chain

    def to_json(self):
        payload = self.roster().to_json()
        payload.update({
            'version': ROSTER_VERSION,
            'chains': dict(sorted(self.chains.items())),
            'rover_chains': {form.name: self.rover_chains[form] for form in ROVER_FORMS if form in self.rover_chains},
        })
        return payload

    @classmethod
    def from_json(cls, payload):
        # 用谁看 owned / rover_forms: 第 1、2 版就是它; 第 3 版顶层写的是三个本勾的人合起来, 正好是统一以后的
        single = Roster.from_json(payload)
        book = cls(members=set(single.owned), rover_forms=set(single.rover_forms))
        payload = payload if isinstance(payload, dict) else {}
        chains = payload.get('chains')
        if isinstance(chains, dict):  # 第 3 版起另记命座(没勾的人也有)
            known = all_characters()
            book.chains = {name: _clean_chain(value) for name, value in chains.items()
                           if name in known and name != ROVER and _clean_chain(value) is not None}
        else:
            book.chains = {name: entry['chain'] for name, entry in single.owned.items() if entry['chain'] is not None}
        rover_chains = payload.get('rover_chains')
        if isinstance(rover_chains, dict):
            book.rover_chains = {_form_from_key(key): _clean_chain(value) for key, value in rover_chains.items()
                                 if _form_from_key(key) is not None and _clean_chain(value) is not None}
        else:
            book.rover_chains = {form: entry['chain'] for form, entry in single.rover_forms.items()
                                 if entry['chain'] is not None}
        return book


def load_book(path=None):
    path = Path(path) if path else default_roster_path()
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return RosterBook()
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        logger.warning(f'endgame roster unreadable, start empty: {path} {e}')
        return RosterBook()
    return RosterBook.from_json(payload)


def load_roster(path=None):
    """用的人(三个本的配队、打本都用这个)。"""
    return load_book(path).roster()


def save_book(book, path=None):
    path = Path(path) if path else default_roster_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(book.to_json(), ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)
    return path
