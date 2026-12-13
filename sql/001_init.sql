-- Options Regime Engine: schema for any PostgreSQL 14+ database.

create table if not exists underlyings (
  ticker      text primary key,
  sec_type    text not null default 'STK',      -- STK or IND
  exchange    text not null default 'SMART',
  currency    text not null default 'USD',
  sector      text,
  has_options boolean not null default true,
  active      boolean not null default true
);

create table if not exists daily_bars (
  ticker text not null references underlyings(ticker),
  date   date not null,
  open   double precision,
  high   double precision,
  low    double precision,
  close  double precision,
  volume double precision,
  primary key (ticker, date)
);

create table if not exists iv_daily (
  ticker text not null references underlyings(ticker),
  date   date not null,
  iv30   double precision,
  primary key (ticker, date)
);

create table if not exists regime_snapshots (
  id           bigint generated always as identity primary key,
  captured_at  timestamptz not null default now(),
  ticker       text not null references underlyings(ticker),
  source       text not null,                   -- nightly | intraday
  spot         double precision,
  iv30         double precision,
  ivr          double precision,
  ivp          double precision,
  hv20         double precision,
  hv60         double precision,
  iv_hv        double precision,
  atm_iv_front double precision,
  atm_iv_back  double precision,
  front_dte    integer,
  back_dte     integer,
  term_ratio   double precision,
  put25_iv     double precision,
  call25_iv    double precision,
  skew_25d     double precision,
  ma50         double precision,
  ma200        double precision,
  trend        text,
  vol_level    text,
  vrp          text,
  vol_bias     text,
  structures   jsonb not null default '[]'::jsonb,
  notes        jsonb not null default '[]'::jsonb
);
create index if not exists regime_snapshots_ticker_time on regime_snapshots (ticker, captured_at desc);

create table if not exists market_regime (
  id          bigint generated always as identity primary key,
  captured_at timestamptz not null default now(),
  source      text not null,
  vix         double precision,
  vix3m       double precision,
  vix_ratio   double precision,
  spy_trend   text,
  label       text
);
create index if not exists market_regime_time on market_regime (captured_at desc);

-- Example universe. SPY, VIX and VIX3M are required by the market-regime logic.
insert into underlyings (ticker, sec_type, exchange, currency, sector, has_options) values
  ('SPY',   'STK', 'SMART', 'USD', 'Index ETF', true),
  ('QQQ',   'STK', 'SMART', 'USD', 'Index ETF', true),
  ('IWM',   'STK', 'SMART', 'USD', 'Index ETF', true),
  ('VIX',   'IND', 'CBOE',  'USD', 'Volatility', false),
  ('VIX3M', 'IND', 'CBOE',  'USD', 'Volatility', false)
on conflict (ticker) do nothing;
