"""Admin combat overrides, read once when a match starts."""

import json
from functools import lru_cache
import sys

import storage


SETTING = 'admin_combat_balance_v1'
STATS = {
    'iHp': ('Máu', 1, 1_000_000),
    'iAttack': ('Công vật lý', 0, 100_000),
    'iEgAtk': ('Công năng lượng', 0, 100_000),
    'iArmor': ('Giáp vật lý', 0, 100_000),
    'iEgArmor': ('Giáp năng lượng', 0, 100_000),
    'iCentesis': ('Xuyên giáp', 0, 100_000),
    'iEgCtsis': ('Xuyên kháng năng lượng', 0, 100_000),
    'iSpeed': ('Tốc độ', 12, 2_000),
}
SKILLS = {
    'damage': ('Sát thương (%)', 1, 1000),
    'cooldown': ('Hồi chiêu và hồi lượt (%)', 1, 1000),
    'effect': ('Thời gian hiệu ứng (%)', 1, 1000),
}
PHASES = {
    'dash': ('Thời gian lướt (%)', 25, 400),
    'windup': ('Thời gian niệm chiêu (%)', 25, 400),
    'aura': ('Thời gian duy trì hào quang (%)', 25, 400),
}
SLOT_NAMES = {1: 'E', 2: 'Space', 10: 'R'}
SLOT_FIELDS = {1: 'nSkill1', 2: 'nSkill2', 10: 'nSkill4'}


class BalanceError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def snapshot(db=None):
    if db is None:
        with storage.connection() as connection:
            return snapshot(connection)
    row = db.execute('SELECT value FROM settings WHERE name=?', (SETTING,)).fetchone()
    return json.loads(row[0]) if row else {'revision': 0, 'tanks': {}, 'skills': {}}


@lru_cache(maxsize=8)
def _catalog(database):
    from battle_runtime import tank_action_classes
    from bot_setup import AI_TANKS
    from combat_data import table_row

    result = {}
    for tank, cls in tank_action_classes().items():
        base = table_row('TankBaseTemplate_table.xml', nTankId=tank)
        slots = getattr(sys.modules[cls.__module__], 'SLOTS', None)
        skills = []
        for slot, label in SLOT_NAMES.items():
            ident = slots.get(slot) if isinstance(slots, dict) else int(base.get(SLOT_FIELDS[slot]) or 0)
            if ident:
                phases = getattr(cls, 'balance_phases', {}).get(slot, ())
                skills.append({'slot': slot, 'label': label, 'id': ident, 'phases': phases})
        result[tank] = {'id': tank, 'name': AI_TANKS[tank], 'skills': skills}
    return result


def _fields(definitions):
    return [{'key': key, 'label': label, 'min': low, 'max': high}
            for key, (label, low, high) in definitions.items()]


def catalog():
    tanks = _catalog(str(storage.database_path()))
    return dict(tanks=sorted(tanks.values(), key=lambda row: row['name'].casefold()),
                stat_fields=_fields(STATS), skill_fields=_fields(SKILLS))


def _target(tank, kind, index):
    catalog = _catalog(str(storage.database_path()))
    if type(tank) is not int or tank not in catalog or type(index) is not int:
        raise BalanceError('balance_target_invalid', 'Tank hoặc cấp/ô kỹ năng không hợp lệ.')
    if kind == 'tanks' and 1 <= index <= 6:
        return STATS
    if kind == 'skills':
        for skill in catalog[tank]['skills']:
            if skill['slot'] == index:
                return {**SKILLS, **{key: PHASES[key] for key in skill['phases']}}
    raise BalanceError('balance_target_invalid', 'Cấp hoặc kỹ năng này chưa được hỗ trợ.')


def _defaults(tank, kind, index, fields):
    if kind == 'skills':
        return dict.fromkeys(fields, 100)
    from combat_data import tank_stats
    stats = tank_stats(tank, index)
    return {key: int(stats[key]) for key in STATS}


def entry(config, tank, kind, index):
    fields = _target(tank, kind, index)
    defaults = _defaults(tank, kind, index, fields)
    overrides = config[kind].get(str(tank), {}).get(str(index), {})
    return dict(revision=config['revision'], fields=_fields(fields), defaults=defaults,
                values={key: overrides.get(key, value) for key, value in defaults.items()})


def save(body):
    if set(body) != {'tank', 'kind', 'index', 'revision', 'values'}:
        raise BalanceError('balance_invalid', 'Nội dung chỉnh cân bằng không hợp lệ.')
    tank, kind, index = body['tank'], body['kind'], body['index']
    fields = _target(tank, kind, index)
    values, revision = body['values'], body['revision']
    if (not isinstance(values, dict) or any(
            key not in fields or type(value) is not int or not fields[key][1] <= value <= fields[key][2]
            for key, value in values.items()) or type(revision) is not int):
        raise BalanceError('balance_invalid', 'Giá trị chỉnh cân bằng nằm ngoài giới hạn.')
    defaults = _defaults(tank, kind, index, fields)
    overrides = {key: value for key, value in values.items() if value != defaults[key]}
    with storage.connection(write=True) as db:
        config = snapshot(db)
        if revision != config['revision']:
            raise BalanceError('balance_changed', 'Cấu hình đã thay đổi. Bấm Tải lại trước khi lưu.')
        group = config[kind]
        tank_key, index_key = str(tank), str(index)
        existing = group.get(tank_key, {}).get(index_key, {})
        if overrides != existing:
            if overrides:
                group.setdefault(tank_key, {})[index_key] = overrides
            else:
                del group[tank_key][index_key]
                if not group[tank_key]:
                    del group[tank_key]
            config['revision'] += 1
            db.execute('INSERT INTO settings(name,value) VALUES(?,?) '
                       'ON CONFLICT(name) DO UPDATE SET value=excluded.value',
                       (SETTING, json.dumps(config, separators=(',', ':'))))
    return dict(revision=config['revision'], fields=_fields(fields), defaults=defaults,
                values={**defaults, **overrides})


def tank_overrides(config, tank, level):
    return config.get('tanks', {}).get(str(tank), {}).get(str(level))


def skill_overrides(config, tank, slot):
    return config.get('skills', {}).get(str(tank), {}).get(str(slot))


class CastArgs(tuple):
    """Preserve attribution for delayed events while keeping the event arguments unchanged."""

    def __new__(cls, args, origin):
        result = super().__new__(cls, args)
        result.origin = origin
        return result
