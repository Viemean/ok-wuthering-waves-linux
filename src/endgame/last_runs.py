"""三个本上次自动打的结果, 首页右卡「上次」那两格用。

每个本开放时间不一样(用户 12-09 说的), 首页看「上次哪天打的、打了几层」就知道这期打没打。
自动深塔/矩阵/海墟打完(report, 停下来也算)各写一次 cache/endgame/last_runs.json:
{玩法: {'done': 打成了几层/几队, 'total': 这次排了几层(矩阵没有, 0), 'time': 时间戳, 'rehearsal': 只编队不开打}}
"""
import json
import os
import time
from pathlib import Path

from ok import Logger

logger = Logger.get_logger(__name__)

LAST_RUNS_FILE = Path('cache') / 'endgame' / 'last_runs.json'

# 算「打成了」的结果(三个任务 record 写的状态): 满印记/满分跳过的层这期已经打完了, 也算
DONE_STATUS = {
    'tower': ('成功', '编好了', '跳过'),
    'matrix': ('打完', '编好了'),
    'wastes': ('打完', '编好了', '跳过'),
}


def count_done(mode, results):
    """任务的 results [(位置, 队, 状态, 原因), …] 里打成了几个。"""
    statuses = DONE_STATUS.get(mode, ())
    return sum(1 for row in results or () if len(row) >= 3 and row[2] in statuses)


def load_last_runs(path=LAST_RUNS_FILE):
    """{玩法: 记录}; 文件没有或坏了返回空的。"""
    try:
        with open(path, encoding='utf-8') as file:
            data = json.load(file)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.warning(f'endgame: read {path} failed: {e}')
        return {}
    return {mode: record for mode, record in data.items() if isinstance(record, dict)} \
        if isinstance(data, dict) else {}


def save_last_run(mode, results, planned=0, rehearsal=False, path=LAST_RUNS_FILE, now=None):
    """记这个本这一次的结果; 一个都没打(results 空)不记。写不进去只记日志, 不让打本报错。"""
    if not results:
        return
    data = load_last_runs(path)
    data[mode] = {'done': count_done(mode, results), 'total': max(int(planned or 0), len(results)),
                  'time': float(time.time() if now is None else now), 'rehearsal': bool(rehearsal)}
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(temp, 'w', encoding='utf-8') as file:
            json.dump(data, file, ensure_ascii=False, indent=1)
        os.replace(temp, path)
    except OSError as e:
        logger.warning(f'endgame: save {path} failed: {e}')
