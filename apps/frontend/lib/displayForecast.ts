export type DisplayForecastMethod =
  | 'ml'
  | 'ml_unavailable'
  | 'options_math'
  | 'options_indicative'
  | 'straddle_implied'
  | 'historical'
  | 'historical_prior';

export type MLForecastStatus =
  | 'available'
  | 'unavailable_inputs'
  | 'unavailable_model'
  | 'unavailable_event';

export type OptionsForecastStatus = 'decision_eligible' | 'indicative' | 'unavailable';

export type ForecastFallbackReason =
  | 'options_held'
  | 'quote_quality'
  | 'no_same_strike_pair'
  | 'no_event_expiry'
  | 'insufficient_ticker_history'
  | null;

export type DisplayForecastFields = {
  display_forecast_pct?: number | null;
  display_forecast_method?: DisplayForecastMethod | null;
  display_forecast_as_of?: string | null;
  ml_status?: MLForecastStatus | null;
  ml_publication_status?: 'held' | 'eligible' | null;
  ml_publication_reason?: string | null;
  options_status?: OptionsForecastStatus | null;
  fallback_reason?: ForecastFallbackReason;
  historical_event_count?: number | null;
  options_publication_status?: 'held' | null;
  options_publication_source_date?: string | null;
};

export type EarningsActuals = {
  eps_actual?: number | null;
  revenue_actual?: number | null;
  actual?: number | null;
  realized_move_pct?: number | null;
};

export function hasEarningsActuals(fields: EarningsActuals | null | undefined): boolean {
  return [fields?.eps_actual, fields?.revenue_actual, fields?.actual, fields?.realized_move_pct]
    .some((value) => value != null && Number.isFinite(value));
}

type LegacyDisplayForecastFields = DisplayForecastFields & EarningsActuals & {
  earnings_date?: string | null;
  date?: string | null;
  em_ml_pct?: number | null;
  em_straddle_pct?: number | null;
  em_iv_pct?: number | null;
  straddle_pct?: number | null;
  iv_pct?: number | null;
  hist_move_med_4q?: number | null;
  hist_move_avg_4q?: number | null;
};

const MARKET_DATE_FORMAT = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
});

export function displayForecastLabel(method: DisplayForecastMethod | null | undefined): string {
  switch (method) {
    case 'ml':
      return 'ML forecast';
    case 'ml_unavailable':
      return 'Forecast unavailable';
    case 'options_math':
    case 'options_indicative':
      return 'IV forecast';
    case 'straddle_implied':
      return 'Straddle implied';
    case 'historical':
      return 'Historical median';
    case 'historical_prior':
      return 'Historical prior';
    default:
      return 'Expected move';
  }
}

export function displayForecastClass(method: DisplayForecastMethod | null | undefined): string {
  switch (method) {
    case 'ml':
      return 'qv-forecast qv-forecast--ml';
    case 'options_math':
    case 'straddle_implied':
      return 'qv-forecast qv-forecast--options';
    case 'options_indicative':
      return 'qv-forecast qv-forecast--indicative';
    case 'historical':
      return 'qv-forecast qv-forecast--historical';
    case 'historical_prior':
      return 'qv-forecast qv-forecast--prior';
    default:
      return 'qv-forecast';
  }
}

export function isOptionsDisplayForecast(
  method: DisplayForecastMethod | null | undefined,
): boolean {
  return method === 'options_math' || method === 'options_indicative' || method === 'straddle_implied';
}

export function isHistoricalDisplayForecast(
  method: DisplayForecastMethod | null | undefined,
): boolean {
  return method === 'historical' || method === 'historical_prior';
}

export function finiteDisplayForecast(value: number | null | undefined): number | null {
  return value != null && Number.isFinite(value) && value > 0 ? value : null;
}

/** Resolve ML, IV, straddle, then history without reviving held model/option inputs. */
export function resolveDisplayForecastCompat(
  fields: LegacyDisplayForecastFields | null | undefined,
  historicalFallbackPct: number | null | undefined = null,
  earningsDate?: string | null,
): { pct: number | null; method: DisplayForecastMethod | null } {
  const eventDate = (earningsDate ?? fields?.earnings_date ?? fields?.date)?.slice(0, 10);
  const today = MARKET_DATE_FORMAT.format(new Date());
  const upcoming = Boolean(eventDate && eventDate >= today && !hasEarningsActuals(fields));
  const explicitHistorical = finiteDisplayForecast(historicalFallbackPct);
  if (!fields) {
    return explicitHistorical != null
      ? { pct: explicitHistorical, method: 'historical' }
      : { pct: null, method: null };
  }

  const mlHeld = fields.ml_publication_status === 'held' ||
    fields.display_forecast_method === 'ml_unavailable' ||
    (upcoming && (fields.ml_publication_status !== 'eligible' ||
      (fields.ml_status != null && fields.ml_status !== 'available')));
  if (!upcoming && fields.display_forecast_method === 'ml_unavailable') {
    return { pct: null, method: 'ml_unavailable' };
  }
  const optionsHeld = (!eventDate || upcoming) &&
    (fields.options_publication_status === 'held' || fields.options_status === 'unavailable');
  const ml = mlHeld ? null : finiteDisplayForecast(fields.em_ml_pct);
  if (ml != null) return { pct: ml, method: 'ml' };

  const canonical = mlHeld && fields.display_forecast_method === 'ml'
    ? null : finiteDisplayForecast(fields.display_forecast_pct);
  if (canonical != null && fields.display_forecast_method === 'ml') {
    return { pct: canonical, method: 'ml' };
  }

  // A held projection already selected history at its audited cutoff. A
  // later compact median or retained option input cannot replace that value.
  if (
    canonical != null &&
    fields.options_publication_status === 'held' &&
    fields.options_status === 'unavailable' &&
    fields.options_publication_source_date &&
    fields.options_publication_source_date === fields.display_forecast_as_of &&
    (fields.display_forecast_method === 'historical' ||
      fields.display_forecast_method === 'historical_prior')
  ) {
    return { pct: canonical, method: fields.display_forecast_method };
  }

  // An indicative quote has already been screened for quality by the publisher.
  if (
    !optionsHeld && canonical != null && fields.options_status === 'indicative' &&
    (fields.display_forecast_method === 'straddle_implied' ||
      fields.display_forecast_method === 'options_indicative')
  ) {
    return { pct: canonical, method: fields.display_forecast_method };
  }

  const iv = optionsHeld ? null :
    finiteDisplayForecast(fields.em_iv_pct) ?? finiteDisplayForecast(fields.iv_pct);
  if (iv != null) return { pct: iv, method: 'options_math' };

  if (!optionsHeld && canonical != null &&
    (fields.display_forecast_method === 'options_math' || fields.display_forecast_method === 'options_indicative')) {
    return { pct: canonical, method: fields.display_forecast_method };
  }

  const straddle = optionsHeld ? null :
    finiteDisplayForecast(fields.em_straddle_pct) ?? finiteDisplayForecast(fields.straddle_pct);
  if (straddle != null) return { pct: straddle, method: 'straddle_implied' };

  if (!optionsHeld && canonical != null && fields.display_forecast_method === 'straddle_implied') {
    return { pct: canonical, method: 'straddle_implied' };
  }

  const canonicalHistorical =
    canonical != null &&
    (fields.display_forecast_method === 'historical' ||
      fields.display_forecast_method === 'historical_prior')
      ? canonical
      : null;
  const sourceHistorical = canonicalHistorical ?? finiteDisplayForecast(fields.hist_move_med_4q);
  const historical = upcoming
    ? sourceHistorical ?? ('hist_move_med_4q' in fields ? null : explicitHistorical)
    : explicitHistorical ?? sourceHistorical;
  if (historical != null) {
    return {
      pct: historical,
      method:
        explicitHistorical != null && (!upcoming || sourceHistorical == null)
          ? 'historical'
          : canonicalHistorical != null
            ? fields.display_forecast_method ?? 'historical'
            : 'historical',
    };
  }

  if (canonical != null && !(optionsHeld && isOptionsDisplayForecast(fields.display_forecast_method))) {
    return {
      pct: canonical,
      method: fields.display_forecast_method ?? null,
    };
  }

  return { pct: null, method: upcoming || fields.display_forecast_method === 'ml_unavailable'
    ? 'ml_unavailable' : mlHeld && fields.display_forecast_method === 'ml'
      ? null : fields.display_forecast_method ?? null };
}
