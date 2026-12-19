"""Validation for visitor-authored notebook records (no model or file access)."""
import copy
import json
import math

KINDS = {'note', 'formula', 'clip', 'question', 'review'}
MAX_RECORDS = 2000


def text(value, field, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError('%s 格式不正确或内容过长' % field)
    return value


def record_id(value):
    return text(value, 'id', 200, required=True)


def snapshot(value):
    if not isinstance(value, dict):
        raise ValueError('来源快照必须是对象')
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError('来源快照无效') from exc
    if len(encoded.encode('utf-8')) > 65536:
        raise ValueError('来源快照过大')
    return copy.deepcopy(value)


def entry(value):
    if not isinstance(value, dict) or not isinstance(value.get('kind'), str) or value['kind'] not in KINDS:
        raise ValueError('笔记类型无效')
    allowed = {'id', 'kind', 'title', 'text', 'latex', 'page', 'bounds', 'detail', 'tags', 'resolved', 'ts', 'idx', 'source'}
    if set(value) - allowed:
        raise ValueError('笔记包含未知字段')
    result = {'id': record_id(value.get('id')), 'kind': value['kind']}
    for key, limit in [('title', 500), ('text', 20000), ('latex', 10000), ('detail', 20000)]:
        if key in value:
            result[key] = text(value[key], key, limit)
    for key, minimum in [('page', 1), ('idx', 0)]:
        if key in value:
            number = value[key]
            if number is not None and (type(number) is not int or number < minimum or number > 1000000):
                raise ValueError('%s 无效' % key)
            result[key] = number
    if 'bounds' in value:
        bounds = value['bounds']
        if bounds is not None and (not isinstance(bounds, list) or len(bounds) != 4 or any(
                type(n) not in (int, float) or not math.isfinite(n) or n < 0 or n > 1 for n in bounds)
                or bounds[2] < bounds[0] or bounds[3] < bounds[1]):
            raise ValueError('选区坐标无效')
        result['bounds'] = copy.deepcopy(bounds)
    tags = value.get('tags', [])
    if not isinstance(tags, list) or len(tags) > 30:
        raise ValueError('最多添加 30 个标签')
    result['tags'] = list(dict.fromkeys(text(t, '标签', 80, required=True) for t in tags))
    if 'resolved' in value:
        if type(value['resolved']) is not bool:
            raise ValueError('问题状态无效')
        result['resolved'] = value['resolved']
    if 'ts' in value:
        ts = value['ts']
        if type(ts) not in (int, float) or not math.isfinite(ts) or ts < 0 or ts > 1e16:
            raise ValueError('时间戳无效')
        result['ts'] = ts
    if 'source' in value and value['source'] is not None:
        result['source'] = snapshot(value['source'])
    return result


def note(value):
    if not isinstance(value, dict):
        raise ValueError('批注格式无效')
    result = snapshot(value)
    record_id(result.get('id'))
    text(result.get('text'), '批注', 20000, required=True)
    if 'idx' in result and result['idx'] is not None and (type(result['idx']) is not int or not 0 <= result['idx'] <= 1000000):
        raise ValueError('段落编号无效')
    for key in ('source', 'anchor_source'):
        if key in result and result[key] is not None:
            source = snapshot(result[key])
            if 'text' in source:
                text(source['text'], '来源文字', 60000)
    if 'anchor_status' in result and result['anchor_status'] not in ('attached', 'unresolved'):
        raise ValueError('批注锚点状态无效')
    if 'anchor_indices' in result:
        indices = result['anchor_indices']
        if not isinstance(indices, list) or len(indices) > 10000 or any(
                type(i) is not int or not 0 <= i <= 1000000 for i in indices):
            raise ValueError('批注锚点段落无效')
    if 'anchor_reason' in result:
        text(result['anchor_reason'], '锚点原因', 200)
    return result


def upsert(records, value):
    if not any(r.get('id') == value['id'] for r in records) and len(records) >= MAX_RECORDS:
        raise ValueError('本篇记录已达到数量上限')
    return [value if r.get('id') == value['id'] else r for r in records] if any(
        r.get('id') == value['id'] for r in records) else [*records, value]
