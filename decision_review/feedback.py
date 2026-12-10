"""Brief model-labelled speech; never an execution command."""
import time
import re
import math

from .snapshot import _clean


def voice_summary(record: dict, *, now_ms: int | None = None) -> str | None:
    if not isinstance(record, dict) or record.get('status')!='completed':return None
    output=record.get('output')
    direction=output.get('advisory_direction') if isinstance(output, dict) else None
    label={'LONG':'long bias','SHORT':'short bias','WAIT':'wait'}.get(direction) if isinstance(direction, str) else None
    if label is None:return None
    now_ms=int(time.time()*1000) if now_ms is None else now_ms
    snapshot=record.get('snapshot_ms')
    historical=not isinstance(snapshot,(int,float)) or now_ms-snapshot>90000
    return ('Historical model assessment: ' if historical else 'Model assessment: ')+label+'.'


def voice_explanation(record: dict, *, now_ms: int | None = None) -> str | None:
    verdict = voice_summary(record, now_ms=now_ms)
    output = record.get('output') or {}
    if not verdict or not isinstance(output, dict):
        return None

    def readable(value: object) -> str:
        if not isinstance(value, str):
            return ''
        value = _clean(value)
        if (not isinstance(value, str) or re.search(r'\[[^\]]*redacted[^\]]*\]', value, re.I)
                or value.lstrip().startswith(('{', '[')) or '```' in value
                or re.search(r'[\{\[]\s*"[^"\n]+"\s*:', value)):
            return ''
        value = re.sub(r'\b(?:[a-f0-9]{32,}|[A-Za-z0-9_-]{40,}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})\b', '', value, flags=re.I)
        return ' '.join(value.split()).strip(' ,.;:')

    summary = readable(output.get('concise_summary'))
    if not summary:
        return None
    parts = [verdict, f'Summary: {summary}.']
    for label, key in [('Horizon', 'horizon')]:
        value = readable(output.get(key))
        if value:
            parts.append(f'{label}: {value}.')
    for label, key in [('Supporting evidence', 'supporting_evidence'),
                       ('Conflicting evidence', 'conflicting_evidence'), ('Missing inputs', 'missing_inputs')]:
        items = output.get(key)
        values = [readable(item) for item in items if isinstance(item, str)] if isinstance(items, list) else []
        values = [item for item in values if item]
        if values:
            parts.append(f'{label}: ' + '. '.join(values) + '.')
    scenarios = output.get('conditional_scenarios')
    for scenario in scenarios if isinstance(scenarios, list) else []:
        if not isinstance(scenario, dict) or not readable(scenario.get('condition')):
            continue
        direction = scenario.get('direction')
        direction = direction.lower() if isinstance(direction, str) and direction in {'LONG', 'SHORT', 'WAIT'} else 'waiting'
        sentence = f"If {readable(scenario['condition'])}, the model considers {direction}"
        target = scenario.get('target_range')
        if (isinstance(target, dict) and target.get('unit') in {'USD', 'USDT', 'price'}
                and all(isinstance(target.get(key), (int, float)) and not isinstance(target[key], bool)
                        and math.isfinite(target[key]) and target[key] > 0 for key in ('low', 'high'))
                and target['low'] <= target['high']):
            sentence += f" with a possible {target['low']:g} to {target['high']:g} {target['unit']} range"
        sentence += '. '
        rationale = readable(scenario.get('rationale'))
        invalidation = readable(scenario.get('invalidation'))
        if rationale:
            sentence += rationale + '. '
        if invalidation:
            sentence += 'This scenario may be invalidated if ' + invalidation + '.'
        parts.append(sentence)
    limitation = readable(output.get('limitations'))
    if limitation:
        parts.append('Limitations: ' + limitation + '.')
    return ' '.join(parts)
