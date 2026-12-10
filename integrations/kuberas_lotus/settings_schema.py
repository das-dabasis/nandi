"""Native editor metadata for the existing LivePreferences contract."""

GROUPS = [
    ('Signal and freshness', [
        ('signal_threshold','Signal threshold','int'),
        ('research_max_age_candles','Maximum evidence age (candles)','int'),
        ('research_book_max_age_seconds','Maximum book age (seconds)','int')]),
    ('Bollinger entry', [('bollinger_entry_period','Period','int'),('bollinger_entry_stddev','Standard deviations','float')]),
    ('Bollinger safety', [
        ('bollinger_safety_enabled','Enabled','bool'),('bollinger_safety_interval','Timeframe (minutes)','int'),
        ('bollinger_safety_period','Period','int'),('bollinger_safety_stddev','Standard deviations','float'),
        ('bollinger_safety_lookback','Lookback (candles)','int')]),
    ('Reversion safety', [
        ('reversion_safety_enabled','Enabled','bool'),('reversion_safety_interval','Timeframe (minutes)','int'),
        ('reversion_safety_period','Period','int'),('reversion_safety_stddev','Standard deviations','float'),
        ('reversion_safety_lookback','Lookback (candles)','int'),('reversion_safety_recent_window','Recent window (candles)','int')]),
    ('SafeEntry', [
        ('safe_entry_enabled','Enabled','bool'),('safe_distance_usdt','Rebound (USDT; blank uses fraction)','nullable'),
        ('safe_distance_pct','Rebound fraction (0.0007 = 0.07%)','float'),('safe_confirm_ticks','Confirmations','int'),
        ('safe_max_wait','Maximum wait (seconds)','int'),('safe_min_tick','Minimum tick movement (USDT)','float'),
        ('safe_poll_interval','Poll interval (seconds)','float')]),
    ('Progressive trailing', [
        ('progressive_trailing_enabled','Enabled','bool'),('peak_roi_stop','Peak ROI stop fraction (negative)','float'),
        ('min_stop_move','Minimum stop movement (USDT)','float')]),
    ('Profit protection', [
        ('profit_lock_enabled','Enabled','bool'),('profit_lock_buffer_roi','ROI buffer fraction','float'),
        ('profit_lock_step_roi','ROI step fraction','float'),('profit_lock_min_net_profit','Minimum net profit (USDT)','float'),
        ('profit_lock_round_trip_fee','Round-trip fee (USDT)','float'),('profit_lock_min_move_roi','Minimum ROI movement fraction','float')]),
]

FIELD_TYPES = {name: kind for _, fields in GROUPS for name, _, kind in fields}


def groups():
    return [{'title': title, 'fields': [{'id': name, 'label': label, 'kind': kind}
                                     for name, label, kind in fields]} for title, fields in GROUPS]
