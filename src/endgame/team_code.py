"""打本时每支队用哪份代码, 以及程序自己按 F 开战时让队伍代码认得。

配队挑中的是一份轴(AxisEntry), 打本时要落到一个能加载的地方:
    内置标准队 / 按定位凑的   → 'builtin': 这队这次用内置代码, 队伍目录里有自定义代码也不用
    本地正在生效的就是这份    → 不覆盖, 照常从 configs/custom_teams 加载
    本地存档里有              → 那个存档目录
    只有工坊有                → 先下到存档(不动生效的那份), 再用存档目录

覆盖表挂在任务上: task.team_code_overrides = {队伍键: 目录 或 'builtin'}, CharFactory.apply_team_char_classes
认人时按它加载。configs/custom_teams 一个文件都不碰, 任务结束清掉覆盖就恢复, 中途崩了也不会留下换过去的状态,
角色代码页显示的也还是原来那份。
"""
import hashlib
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from ok import Logger

from src.char.CustomCharLoader import TEAM_CODE_OVERRIDE_BUILTIN, get_custom_team_folder, normalize_team
from src.combat.AxisWatch import f_settings
from src.endgame.characters import team_zh

logger = Logger.get_logger(__name__)

# 程序按了 F 以后等「F 之后等待(秒)」时多等的一点: 等完马上开打, 第一下 do_perform 紧接着就来问启动轴门, 差一毫秒也会被挡
F_DELAY_MARGIN = 0.05
# 等的时候按键时刻可能被往后挪(物理 F 监视看得到前台发的键, 会再记一次, 比这里晚一点), 跟着多等, 但最多多等这么久
F_DELAY_EXTRA_CAP = 1.0
F_DELAY_TRIES = 10  # sleep 没睡够也别在这里打转

CODE_BUILTIN = 'builtin'
CODE_LIVE = 'live'
CODE_VARIANT = 'variant'
CODE_DOWNLOAD = 'download'
CODE_MISSING = 'missing'
CODE_STATUS_LABELS = {
    CODE_BUILTIN: '内置代码',
    CODE_LIVE: '本地生效中',
    CODE_VARIANT: '本地存档',
    CODE_DOWNLOAD: '要下载',
    CODE_MISSING: '找不到代码',
}


def code_status(entry):
    if not entry.runs_custom_code:
        return CODE_BUILTIN
    if entry.local_folder:
        if not Path(entry.local_folder).is_dir():
            # 目录在配队之后被删了/换了: 工坊有就重新下
            return CODE_DOWNLOAD if entry.code else CODE_MISSING
        return CODE_LIVE if entry.is_live else CODE_VARIANT
    return CODE_DOWNLOAD if entry.code else CODE_MISSING


def code_status_label(entry):
    return CODE_STATUS_LABELS[code_status(entry)]


def ensure_local_copy(entry):
    """工坊里才有的轴下到存档库(不动生效的那份), 返回带上本地目录的条目; 本地本来就有的原样返回。

    要联网, 放后台线程。下下来的和生效的那份一字不差时, 直接算「本地生效中」。"""
    if code_status(entry) != CODE_DOWNLOAD:
        return entry
    from src.char.TeamVariants import active_variant_id, add_variant_from_archive, get_variant_root
    from src.char.Workshop import download_workshop_archive
    info = download_workshop_archive(entry.code)
    if tuple(normalize_team(info['team'])) != tuple(entry.members):
        raise ValueError(f'工坊包里的队伍和索引对不上: {entry.filename}')
    variant_id, added = add_variant_from_archive(info)
    live = get_custom_team_folder(entry.members)
    if live.is_dir() and variant_id == active_variant_id(entry.members):
        logger.info(f'endgame: {entry.filename} is the live code of {entry.team_key}')
        return replace(entry, local_folder=str(live), is_live=True, variant_id=variant_id)
    folder = get_variant_root(entry.members) / variant_id
    logger.info(f'endgame: {entry.filename} -> {folder} ({"added" if added else "already stored"})')
    return replace(entry, local_folder=str(folder), is_live=False, variant_id=variant_id)


def code_tag(entry):
    """这份轴打的时候实际跑的代码的指纹(10 位摘要), 出分模型拿它分「换没换过代码」(matrix_model.code_weight):
    几个人各自加载的角色代码(队伍目录或存档里的 <类名>.py, 没有就是内置的)连起来取摘要, 内置标准队就是几个人的内置代码。
    内置模式的目录里放的内置代码副本跑的是现在的内置代码(见 CustomCharLoader.read_folder_char_code), 按现在的算。
    共用的模块(MacroKit 之类)不算。还没下到本地的、找不到的、读不了的: ''(不知道, 不分)。"""
    status = code_status(entry)
    if status in (CODE_DOWNLOAD, CODE_MISSING):
        return ''
    try:
        from src.char.CharFactory import char_dict
        from src.char.CustomCharLoader import read_builtin_char_code, read_folder_char_code
        classes = {info['cls'].__name__: info['cls'] for info in char_dict.values()}
        digest = hashlib.md5()
        for name in sorted(entry.members):
            text = read_builtin_char_code(classes[name]) if status == CODE_BUILTIN \
                else read_folder_char_code(entry.local_folder, entry.members, classes[name])
            digest.update(f'{name}\n{text.replace(chr(13) + chr(10), chr(10))}\n'.encode('utf-8'))
    except Exception as e:  # noqa: BLE001 算不出来就当不知道
        logger.warning(f'endgame: code tag of {entry.team_key} failed: {e}')
        return ''
    return digest.hexdigest()[:10]


def override_for(entry):
    """这份代码在覆盖表里写什么: 'builtin' / 存档目录 / None(就用生效的那份, 不用覆盖)。"""
    status = code_status(entry)
    if status == CODE_BUILTIN:
        return TEAM_CODE_OVERRIDE_BUILTIN
    if status == CODE_LIVE:
        return None
    if status == CODE_VARIANT:
        return str(Path(entry.local_folder).resolve())
    raise ValueError(f'{team_zh(entry.members)} 选的「{entry.title}」还没下到本地')


def build_overrides(entries):
    """要用的几份代码 -> 覆盖表。同一支队只能用一份, 选了两份不一样的直接报错(配队每队只出一份, 不该发生)。"""
    chosen = {}
    for entry in entries:
        value = override_for(entry)
        key = entry.team_key
        if key in chosen and chosen[key] != value:
            raise ValueError(f'{team_zh(entry.members)} 选了两份不同的代码')
        chosen[key] = value
    return {key: value for key, value in chosen.items() if value is not None}


@contextmanager
def use_team_code(task, overrides):
    """打本期间按覆盖表加载队伍代码, 出来恢复原来的(一般是没有覆盖)。"""
    previous = getattr(task, 'team_code_overrides', None)
    task.team_code_overrides = dict(overrides)
    try:
        yield task.team_code_overrides
    finally:
        task.team_code_overrides = previous


def program_f_delay(task):
    """「F 之后等待(秒)」(自动战斗的设置): 手动按 F 时等这么久才开打, 持宏队伍的启动轴门也按它等怪。读不到当 0。"""
    try:
        return max(0.0, float(f_settings(task)[1]))
    except Exception:  # noqa: BLE001 设置读不出来就当不用等, 别让打本停在这
        return 0.0


def note_program_f_press(task, now=None, pressed=True):
    """程序自己开打: 记成玩家亲手按了 F, 持宏队伍第一下 do_perform 就从启动轴第一格开始。返回记下的按键时刻。

    持宏队伍的启动轴靠 task._f_last_press(物理 F)重新武装, 程序发的 F 物理 F 监视看不到, 这里补上。
    队伍代码的启动轴门(opener_blocked_by)在按键后不满「F 之后等待(秒)」时说「还在等怪」、不跑启动轴:
    有的队先跑一整圈循环轴、打完才补启动轴, 有的交回框架空一秒。手动按 F 碰不上, 因为自动战斗等够这个秒数才开打
    (AutoCombatTask.should_start_combat_by_key); 打本以前按完 F 立刻开打(12-14 矩阵实机: 第一下离 F 才
    0.00~0.02 秒, 赞菲维/长露船/日月守/心锁莉都是开打 40~60 秒后才跑启动轴)。所以照手动的来:
        pressed=True   程序刚按了 F: 等够这个秒数再返回, 跟手动一样对齐刷怪
        pressed=False  没按 F(计时已经在走就直接打、海墟过图换下半): 不用等怪, 按键时刻往前记这么多(再多一点), 门直接放行
    """
    delay = program_f_delay(task)
    now = time.time() if now is None else now
    if not pressed:
        now -= delay + F_DELAY_MARGIN
    task._f_last_press = now
    task._f_pressed_at = now
    if pressed and delay > 0:
        _wait_after_f(task, delay)
    return now


def _wait_after_f(task, delay):
    """等到最近一次按键(task._f_last_press, 物理 F 监视可能刚把它往后挪过)过去 delay 秒。停任务时 task.sleep 会抛出去。"""
    sleep = getattr(task, 'sleep', None) or time.sleep
    give_up = time.time() + delay + F_DELAY_MARGIN + F_DELAY_EXTRA_CAP
    for _ in range(F_DELAY_TRIES):
        left = min(task._f_last_press + delay + F_DELAY_MARGIN, give_up) - time.time()
        if left <= 0:
            return
        sleep(left)


OPENER_PRESSES = 3  # 切回 1 号位最多按几次「1」
OPENER_POLLS = 5  # 每按一次最多看几回队伍 HUD(每回隔 OPENER_POLL 秒): 切人动画加刚进场的切人冷却, 一秒内换得过来
OPENER_POLL = 0.2


def put_opener_on_field(task):
    """按 F 开打以前让 1 号位站场。编队时轴的起手排在 1 号位(axis_catalog: 写了号位/开局角色的放第一个),
    第一次进场站场的就是它; 重开、再次挑战以后站场的是上一把最后在场的人(用户 12-20 说的),
    启动轴从起手那人的第一招开始, 不切回来整轴都乱。看队伍 HUD 谁在场(in_team), 不是 1 号位就按「1」, 换过来为止。
    返回 True = 1 号位在场(本来就在或切回来了); HUD 认不出谁在场、切不过来 False(照原样开打)。"""
    visible, current, _count = task.in_team()
    if not visible or current <= 0:
        return bool(visible) and current == 0
    first = current
    for press in range(OPENER_PRESSES):
        task.send_key('1')
        for _ in range(OPENER_POLLS):
            task.sleep(OPENER_POLL)
            next_frame = getattr(task, 'next_frame', None)
            if next_frame is not None:
                next_frame()
            visible, current, _count = task.in_team()
            if visible and current == 0:
                logger.info(f'开打前站场的是 {first + 1} 号位, 切回 1 号位(按了 {press + 1} 次「1」)')
                for char in getattr(task, 'chars', None) or ():
                    if char is not None:
                        char.is_current_char = char.index == 0
                return True
    logger.info(f'开打前站场的是 {first + 1} 号位, 按了 {OPENER_PRESSES} 次「1」没切回 1 号位, 照这样开打')
    return False
