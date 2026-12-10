"""Original TradingBot environment-mode resolution, without bot imports."""
import os


def observation_mode(environment=None) -> bool:
    values=os.environ if environment is None else environment
    def value(name,default):
        raw=values.get(name)
        if raw is None or not str(raw).strip():return default
        return str(raw).strip().lower() in {'1','true','yes','on'}
    return value('KUBERAS_OBSERVATION_MODE',value('TRADINGAI_OBSERVATION_MODE',True))
