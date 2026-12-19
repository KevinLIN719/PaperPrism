"""Conservative personal-note relocation; original evidence is never overwritten."""
import copy
import re
import unicodedata


def normalized(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text or "")).strip()


def capture(note, parsed):
    result = copy.deepcopy(note)
    if not isinstance(result.get('source'), dict) or not result['source'].get('text'):
        idx = result.get('idx')
        para = next((p for p in (parsed or {}).get('paras', [])
                     if type(idx) is int and p.get('i') == idx), None)
        if para is not None:
            result['source'] = {key: para.get(key) for key in ('page', 'text')}
            result['source'].update(idx=idx, parse_version=(parsed or {}).get('parse_version'))
        elif not isinstance(result.get('source'), dict):
            result['source'] = {'idx': idx, 'page': None, 'text': '',
                                'parse_version': (parsed or {}).get('parse_version')}
    return result


def attach_current(note, parsed):
    """The reader supplied a concrete selection in this exact parse, even for repeated text."""
    result = capture(note, parsed)
    idx = result.get('idx')
    paras = (parsed or {}).get('paras', [])
    para = paras[idx] if type(idx) is int and 0 <= idx < len(paras) else None
    source = result.get('anchor_source') or result.get('source') or {}
    if (para and para.get('selectable') is not False and para.get('text')
            and source.get('text') == para['text'] and source.get('page') == para.get('page')):
        result.update(anchor_status='attached', anchor_reason='selected', anchor_indices=[idx])
        return result
    return relocate(result, parsed)


def relocate(note, parsed):
    result = copy.deepcopy(note)
    source = result.get('anchor_source') or result.get('source') or {}
    needle = normalized(source.get('text'))
    result.update(idx=None, anchor_indices=[], anchor_status='unresolved')
    if not needle:
        result['anchor_reason'] = 'missing_source'
        return result
    if not parsed:
        result['anchor_reason'] = 'parse_pending'
        return result
    paras = parsed.get('paras', [])
    texts = [normalized(p.get('text')) if p.get('selectable') is not False else '' for p in paras]
    candidates = []
    for start, text in enumerate(texts):
        if not text:
            continue
        # Do not attach a short word to an unrelated longer word.
        pos = text.find(needle)
        if pos >= 0:
            if text.find(needle, pos + 1) >= 0:
                result['anchor_reason'] = 'ambiguous'
                return result
            def word(c):
                return c.isascii() and c.isalnum()
            end = pos + len(needle)
            if not ((pos and word(text[pos-1]) and word(needle[0])) or
                    (end < len(text) and word(text[end]) and word(needle[-1]))):
                candidates.append(([start], 'exact' if text == needle else 'merged'))
        # Or it may have been split across adjacent paragraphs.
        combined = text
        if not needle.startswith(combined) or len(combined) >= len(needle):
            continue
        for end in range(start + 1, len(texts)):
            if not texts[end]:
                break
            combined += (' ' if needle[len(combined):].startswith(' ') else '') + texts[end]
            if combined == needle:
                candidates.append((list(range(start,end+1)), 'split'))
                break
            if not needle.startswith(combined):
                break
    if len(candidates) == 1:
        indices, reason = candidates[0]
        result.update(idx=indices[0], anchor_indices=indices, anchor_status='attached', anchor_reason=reason)
    else:
        result['anchor_reason'] = 'ambiguous' if candidates else 'not_found'
    return result


def migrate(notes, old_parse, new_parse):
    return [relocate(capture(note, old_parse), new_parse) for note in notes]
