import { useEffect, useState, useRef, useCallback } from 'react';
import { createChart, CrosshairMode, LineStyle } from 'lightweight-charts';
import './App.css';

const API    = 'http://127.0.0.1:3001';
const ASSETS = ['BTC', 'ETH', 'SOL', 'AVAX', 'LINK', 'ARB', 'SUI'];

const ALL_INDICATORS = [
  { id: 'ema',  label: 'EMA Cross',        desc: 'EMA20 vs EMA50 — trend direction',           color: '#58a6ff' },
  { id: 'vwap', label: 'VWAP',             desc: 'Price vs VWAP — institutional bias',          color: '#a371f7' },
  { id: 'rsi',  label: 'RSI',              desc: 'Momentum — overbought/oversold',              color: '#ffa600' },
  { id: 'bb',   label: 'Bollinger Bands',  desc: 'Mean reversion — price at band extremes',     color: '#8b949e' },
  { id: 'macd', label: 'MACD',             desc: 'Momentum histogram — trend acceleration',     color: '#3fb950' },
  { id: 'smc',  label: 'SMC',              desc: 'Smart Money — Order Blocks, FVGs, structure', color: '#f85149' },
];

const VOTE_COLORS   = { bull: '#3fb950', bear: '#f85149', neutral: '#8b949e' };
const VOTE_ICONS    = { bull: '▲', bear: '▼', neutral: '→' };
const REGIME_COLORS = { trend_up: '#3fb950', trend_down: '#f85149', range: '#58a6ff', high_volatility: '#ffa600', low_liquidity: '#8b949e', event_risk: '#a371f7' };

const fmtPrice = (p) => {
  if (p === null || p === undefined || isNaN(p)) return '—';
  const d = p >= 1000 ? 2 : p >= 1 ? 4 : 6;
  return '$' + Number(p).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
};
const fmtUSD = (v) => '$' + Number(v).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtPct = (v) => `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`;

/* ─── Small UI Components ──────────────────────── */

function VoteBadge({ vote, label }) {
  const c = VOTE_COLORS[vote] || '#8b949e';
  const i = VOTE_ICONS[vote]  || '→';
  return (
    <span className="vote-badge" style={{ color: c, borderColor: c + '44', background: c + '11' }}>
      {i} {label || vote}
    </span>
  );
}

function IndicatorVoteRow({ id, vote, explanation }) {
  const info = ALL_INDICATORS.find(x => x.id === id);
  if (!info) return null;
  return (
    <div className="ind-row">
      <div className="ind-row-left">
        <span className="ind-dot" style={{ background: info.color }} />
        <span className="ind-name">{info.label}</span>
      </div>
      <div className="ind-row-right">
        <VoteBadge vote={vote} />
        <span className="ind-explain">{explanation || '—'}</span>
      </div>
    </div>
  );
}

function AccountCard({ acc, active, onSelect, onReset, onDelete }) {
  const pnl    = acc.realized_pnl ?? 0;
  const equity = acc.cash ?? acc.starting_balance;
  const ret    = ((equity - acc.starting_balance) / acc.starting_balance * 100).toFixed(1);
  return (
    <div className={`acc-card ${active ? 'active' : ''}`} onClick={onSelect}>
      <div className="acc-name">{acc.display_name || acc.name}</div>
      <div className="acc-stats">
        <span className="acc-bal">{fmtUSD(equity)}</span>
        <span className={`acc-ret ${pnl >= 0 ? 'pos' : 'neg'}`}>{fmtPct(parseFloat(ret))}</span>
      </div>
      <div className="acc-meta">{acc.trades || 0} trades · {acc.positions || 0} open</div>
      <div className="acc-actions" onClick={e => e.stopPropagation()}>
        <button className="acc-btn reset" onClick={onReset}>↺ Reset</button>
        {acc.name !== 'default' && (
          <button className="acc-btn del" onClick={onDelete}>✕</button>
        )}
      </div>
    </div>
  );
}

function NewAccountModal({ onClose, onCreate }) {
  const [name, setName]     = useState('');
  const [label, setLabel]   = useState('');
  const [balance, setBalance] = useState('10000');
  const [err, setErr]       = useState('');

  const submit = async () => {
    if (!name.match(/^[a-zA-Z0-9_-]+$/)) { setErr('Name: letters/numbers/- only'); return; }
    const bal = parseFloat(balance);
    if (isNaN(bal) || bal < 100) { setErr('Starting balance must be at least $100'); return; }
    await onCreate({ name: name.toLowerCase(), display_name: label || name, starting_balance: bal });
    onClose();
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="modal-head">Create New Account</div>
        {err && <div className="modal-err">{err}</div>}
        <label className="modal-label">Account ID (no spaces)</label>
        <input className="modal-input" value={name} onChange={e => setName(e.target.value)} placeholder="strategy-test-1" />
        <label className="modal-label">Display Name</label>
        <input className="modal-input" value={label} onChange={e => setLabel(e.target.value)} placeholder="SMC Test Account" />
        <label className="modal-label">Starting Balance (USD)</label>
        <input className="modal-input" value={balance} onChange={e => setBalance(e.target.value)} type="number" min="100" />
        <div className="modal-actions">
          <button className="modal-btn cancel" onClick={onClose}>Cancel</button>
          <button className="modal-btn create" onClick={submit}>Create Account</button>
        </div>
      </div>
    </div>
  );
}

function StrategyPanel({ config, onSave }) {
  const [indicators, setIndicators] = useState(config?.indicators || ['ema','rsi','vwap']);
  const [mode, setMode]             = useState(config?.mode || 'all_must_agree');
  const [useSmc, setUseSmc]         = useState(config?.use_smc || false);
  const [threshold, setThreshold]   = useState(config?.threshold || 70);
  const [saved, setSaved]           = useState(false);

  const toggleInd = (id) => {
    if (id === 'smc') { setUseSmc(p => !p); return; }
    setIndicators(prev =>
      prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]
    );
  };

  const save = async () => {
    await onSave({ indicators, mode, use_smc: useSmc, threshold });
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div className="strat-panel">
      <div className="strat-panel-head">⚙ Strategy Config</div>

      <div className="strat-section-label">Active Indicators</div>
      <div className="strat-ind-grid">
        {ALL_INDICATORS.map(ind => {
          const active = ind.id === 'smc' ? useSmc : indicators.includes(ind.id);
          return (
            <button key={ind.id}
              className={`strat-ind-btn ${active ? 'on' : ''}`}
              style={{ '--ind-color': ind.color }}
              onClick={() => toggleInd(ind.id)}
              title={ind.desc}
            >
              <span className="strat-ind-dot" style={{ background: active ? ind.color : '#8b949e44' }} />
              {ind.label}
            </button>
          );
        })}
      </div>

      <div className="strat-section-label" style={{ marginTop: '0.75rem' }}>Voting Mode</div>
      <div className="strat-mode-row">
        {[
          ['all_must_agree', '🔒 All Must Agree', 'Conservative: every indicator must agree'],
          ['majority',       '⚖ Majority Wins',   'Balanced: more than half must agree'],
          ['any_agrees',     '⚡ Any Agrees',       'Aggressive: any indicator can trigger'],
        ].map(([val, label, title]) => (
          <button key={val} className={`strat-mode-btn ${mode === val ? 'on' : ''}`}
            onClick={() => setMode(val)} title={title}>
            {label}
          </button>
        ))}
      </div>

      <div className="strat-section-label" style={{ marginTop: '0.75rem' }}>Min Score (0-100)</div>
      <div className="strat-threshold-row">
        <input type="range" min="40" max="95" value={threshold}
          onChange={e => setThreshold(parseInt(e.target.value))} className="strat-slider" />
        <span className="strat-threshold-val">{threshold}</span>
      </div>

      <button className={`strat-save-btn ${saved ? 'saved' : ''}`} onClick={save}>
        {saved ? '✓ Saved!' : 'Save Strategy'}
      </button>
    </div>
  );
}

/* ─── Main App ─────────────────────────────────── */

export default function App() {
  const [asset, setAsset]         = useState('BTC');
  const [strategy, setStrategy]   = useState('traditional');
  const [account, setAccount]     = useState('default');
  const [accounts, setAccounts]   = useState([]);
  const [showNewAcc, setShowNewAcc] = useState(false);
  const [showStrategy, setShowStrategy] = useState(false);
  const [strategyConfig, setStrategyConfig] = useState(null);
  const [metrics, setMetrics]     = useState(null);
  const [snapshot, setSnapshot]   = useState(null);
  const [smcData, setSmcData]     = useState(null);
  const [decisions, setDecisions] = useState([]);
  const [tradeHistory, setTradeHistory] = useState([]);
  const [botStatus, setBotStatus] = useState('connecting');
  const [liveTick, setLiveTick]   = useState(null);
  const [overlays, setOverlays]   = useState({ ema20: true, ema50: true, vwap: true, bb: false, rsi: true });
  const [activePanel, setActivePanel] = useState('analysis'); // 'analysis' | 'accounts' | 'strategy' | 'trades'

  const mainContainerRef = useRef(null);
  const rsiContainerRef  = useRef(null);
  const mainChartRef     = useRef(null);
  const rsiChartRef      = useRef(null);
  const series           = useRef({});
  const smcPool          = useRef(null);
  const fetchingRef      = useRef(false);
  const currentAssetRef  = useRef(asset);
  const currentStratRef  = useRef(strategy);
  const currentAccRef    = useRef(account);

  useEffect(() => { currentAssetRef.current  = asset;    }, [asset]);
  useEffect(() => { currentStratRef.current  = strategy; }, [strategy]);
  useEffect(() => { currentAccRef.current    = account;  }, [account]);

  /* ─── CHART INIT ─── */
  useEffect(() => {
    if (!mainContainerRef.current || !rsiContainerRef.current) return;

    const mainChart = createChart(mainContainerRef.current, {
      layout:    { background: { color: 'transparent' }, textColor: '#8b949e', fontSize: 12 },
      grid:      { vertLines: { color: 'rgba(255,255,255,0.04)' }, horzLines: { color: 'rgba(255,255,255,0.04)' } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: 'rgba(255,255,255,0.08)', scaleMargins: { top: 0.06, bottom: 0.04 } },
      timeScale: { borderColor: 'rgba(255,255,255,0.08)', timeVisible: true, secondsVisible: false },
      handleScroll: true, handleScale: true,
    });

    const candle = mainChart.addCandlestickSeries({ upColor:'#3fb950', downColor:'#f85149', borderUpColor:'#3fb950', borderDownColor:'#f85149', wickUpColor:'#3fb950', wickDownColor:'#f85149' });
    const ema20s = mainChart.addLineSeries({ color: '#58a6ff', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: true, title: 'EMA20' });
    const ema50s = mainChart.addLineSeries({ color: '#ffa600', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: true, title: 'EMA50' });
    const vwaps  = mainChart.addLineSeries({ color: '#a371f7', lineWidth: 1.5, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: true, title: 'VWAP' });
    const bbus   = mainChart.addLineSeries({ color: 'rgba(139,148,158,0.4)', lineWidth: 1, lineStyle: LineStyle.Dotted, priceLineVisible: false, lastValueVisible: false, title: 'BB' });
    const bbls   = mainChart.addLineSeries({ color: 'rgba(139,148,158,0.4)', lineWidth: 1, lineStyle: LineStyle.Dotted, priceLineVisible: false, lastValueVisible: false });

    const rsiChart = createChart(rsiContainerRef.current, {
      layout:    { background: { color: 'transparent' }, textColor: '#8b949e', fontSize: 10 },
      grid:      { vertLines: { color: 'rgba(255,255,255,0.03)' }, horzLines: { color: 'rgba(255,255,255,0.03)' } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: 'rgba(255,255,255,0.08)', scaleMargins: { top: 0.1, bottom: 0.1 } },
      timeScale: { borderColor: 'rgba(255,255,255,0.08)', timeVisible: true, secondsVisible: false },
    });
    const rsiLine = rsiChart.addLineSeries({ color: '#a371f7', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: true, title: 'RSI' });
    rsiLine.createPriceLine({ price: 70, color: 'rgba(248,81,73,0.5)', lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true });
    rsiLine.createPriceLine({ price: 30, color: 'rgba(63,185,80,0.5)', lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true });
    rsiLine.createPriceLine({ price: 50, color: 'rgba(255,255,255,0.1)', lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false });

    // Pre-allocate SMC pool
    const MAX_OB = 12, MAX_FVG = 15;
    const obHighPool = [], obLowPool = [], fvgTopPool = [], fvgBotPool = [];
    for (let i = 0; i < MAX_OB; i++) {
      obHighPool.push(mainChart.addLineSeries({ lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, visible: false }));
      obLowPool.push( mainChart.addLineSeries({ lineWidth: 1,   priceLineVisible: false, lastValueVisible: false, visible: false, lineStyle: LineStyle.Dotted }));
    }
    for (let i = 0; i < MAX_FVG; i++) {
      fvgTopPool.push(mainChart.addLineSeries({ lineWidth: 1, priceLineVisible: false, lastValueVisible: false, visible: false, lineStyle: LineStyle.Dashed }));
      fvgBotPool.push(mainChart.addLineSeries({ lineWidth: 1, priceLineVisible: false, lastValueVisible: false, visible: false, lineStyle: LineStyle.Dashed }));
    }
    smcPool.current = { obHighPool, obLowPool, fvgTopPool, fvgBotPool, MAX_OB, MAX_FVG };

    series.current = { candle, ema20: ema20s, ema50: ema50s, vwap: vwaps, bbu: bbus, bbl: bbls, rsi: rsiLine };
    mainChartRef.current = mainChart;
    rsiChartRef.current  = rsiChart;

    // Sync time scales
    let syncing = false;
    mainChart.timeScale().subscribeVisibleLogicalRangeChange(r => { if (!syncing && r) { syncing = true; rsiChart.timeScale().setVisibleLogicalRange(r); syncing = false; } });
    rsiChart.timeScale().subscribeVisibleLogicalRangeChange(r => { if (!syncing && r) { syncing = true; mainChart.timeScale().setVisibleLogicalRange(r); syncing = false; } });

    const ro = new ResizeObserver(() => {
      if (mainContainerRef.current) mainChart.applyOptions({ width: mainContainerRef.current.clientWidth, height: mainContainerRef.current.clientHeight });
      if (rsiContainerRef.current)  rsiChart.applyOptions({ width: rsiContainerRef.current.clientWidth, height: rsiContainerRef.current.clientHeight });
    });
    if (mainContainerRef.current) ro.observe(mainContainerRef.current);
    if (rsiContainerRef.current)  ro.observe(rsiContainerRef.current);
    return () => { ro.disconnect(); mainChart.remove(); rsiChart.remove(); };
  }, []);

  /* ─── OVERLAY VISIBILITY ─── */
  useEffect(() => {
    const sm = series.current;
    if (!sm.ema20) return;
    sm.ema20.applyOptions({ visible: overlays.ema20 });
    sm.ema50.applyOptions({ visible: overlays.ema50 });
    sm.vwap.applyOptions({ visible: overlays.vwap });
    sm.bbu.applyOptions({ visible: overlays.bb });
    sm.bbl.applyOptions({ visible: overlays.bb });
  }, [overlays]);

  useEffect(() => {
    if (rsiContainerRef.current) rsiContainerRef.current.style.display = overlays.rsi ? 'block' : 'none';
  }, [overlays.rsi]);

  /* ─── CLEAR ON SWITCH ─── */
  useEffect(() => {
    setLiveTick(null); setSnapshot(null); setSmcData(null);
    const sm = series.current;
    if (sm.candle) { sm.candle.setData([]); sm.candle.setMarkers([]); }
    if (sm.ema20)  { sm.ema20.setData([]); sm.ema50.setData([]); sm.vwap.setData([]); sm.bbu.setData([]); sm.bbl.setData([]); }
    if (sm.rsi)    sm.rsi.setData([]);
    const pool = smcPool.current;
    if (pool) [...pool.obHighPool, ...pool.obLowPool, ...pool.fvgTopPool, ...pool.fvgBotPool].forEach(s => s.applyOptions({ visible: false }));
  }, [asset, strategy]);

  /* ─── SMC POOL UPDATE ─── */
  const _updateSmcPool = useCallback((smcResult, lastTime) => {
    const pool = smcPool.current;
    if (!pool || !smcResult) return;
    const obs  = (smcResult.order_blocks || []).slice(-pool.MAX_OB);
    const fvgs = (smcResult.fair_value_gaps || []).filter(f => !f.filled).slice(-pool.MAX_FVG);
    pool.obHighPool.forEach((s, i) => {
      if (i < obs.length) { const ob = obs[i]; s.applyOptions({ visible: true, color: ob.type === 'bullish' ? '#3fb95099' : '#f8514999' }); try { s.setData([{time:ob.time,value:ob.high},{time:lastTime,value:ob.high}]); } catch(_) {} }
      else s.applyOptions({ visible: false });
    });
    pool.obLowPool.forEach((s, i) => {
      if (i < obs.length) { const ob = obs[i]; s.applyOptions({ visible: true, color: ob.type === 'bullish' ? '#3fb95055' : '#f8514955' }); try { s.setData([{time:ob.time,value:ob.low},{time:lastTime,value:ob.low}]); } catch(_) {} }
      else s.applyOptions({ visible: false });
    });
    pool.fvgTopPool.forEach((s, i) => {
      if (i < fvgs.length) { const fvg = fvgs[i]; s.applyOptions({ visible: true, color: fvg.type === 'bullish' ? '#3fb95044' : '#f8514944' }); try { s.setData([{time:fvg.time,value:fvg.top},{time:lastTime,value:fvg.top}]); } catch(_) {} }
      else s.applyOptions({ visible: false });
    });
    pool.fvgBotPool.forEach((s, i) => {
      if (i < fvgs.length) { const fvg = fvgs[i]; s.applyOptions({ visible: true, color: fvg.type === 'bullish' ? '#3fb95044' : '#f8514944' }); try { s.setData([{time:fvg.time,value:fvg.bottom},{time:lastTime,value:fvg.bottom}]); } catch(_) {} }
      else s.applyOptions({ visible: false });
    });
  }, []);

  /* ─── ACCOUNTS FETCH ─── */
  const fetchAccounts = useCallback(async () => {
    try {
      const [accRes, metRes] = await Promise.all([
        fetch(`${API}/accounts`),
        fetch(`${API}/metrics?account=${account}`),
      ]);
      if (accRes.ok) setAccounts(await accRes.json());
      if (metRes.ok) setMetrics(await metRes.json());
    } catch (_) {}
  }, [account]);

  useEffect(() => {
    fetchAccounts();
    const id = setInterval(fetchAccounts, 10000);
    return () => clearInterval(id);
  }, [fetchAccounts, account]);

  /* ─── MAIN DATA FETCH ─── */
  const fetchMain = useCallback(async () => {
    if (fetchingRef.current) return;
    fetchingRef.current = true;
    const a = currentAssetRef.current;
    const strat = currentStratRef.current;
    const acc   = currentAccRef.current;
    try {
      const endpoint = strat === 'smc' ? `${API}/smc/${a}` : `${API}/market/${a}?account=${acc}`;
      const [mainRes, decRes, histRes] = await Promise.all([
        fetch(endpoint),
        fetch(`${API}/decisions`),
        fetch(`${API}/trade_history?account=${acc}`),
      ]);
      if (!mainRes.ok) throw new Error(`${mainRes.status}`);
      const data = await mainRes.json();
      if (currentAssetRef.current !== a) return;

      const candles = data.candles;
      const sm = series.current;
      if (!sm.candle || !candles?.length) return;
      sm.candle.setData(candles);
      const lastTime = candles[candles.length - 1].time;

      if (strat === 'smc') {
        sm.ema20.setData([]); sm.ema50.setData([]); sm.vwap.setData([]); sm.bbu.setData([]); sm.bbl.setData([]); sm.rsi.setData([]);
        const smc = data.smc;
        setSmcData(smc);
        const markers = [
          ...(smc.swing_highs||[]).map(sh=>({time:sh.time,position:'aboveBar',color:'#f85149',shape:'arrowDown',text:'SH',size:1})),
          ...(smc.swing_lows ||[]).map(sl=>({time:sl.time,position:'belowBar',color:'#3fb950',shape:'arrowUp', text:'SL',size:1})),
          ...(data.signals||[]).map(s=>({time:s.time,position:s.action==='buy'?'belowBar':'aboveBar',color:s.action==='buy'?'#3fb950':'#f85149',shape:s.action==='buy'?'arrowUp':'arrowDown',text:`${s.action.toUpperCase()} | ${s.reason}`,size:3})),
        ].sort((a,b)=>a.time-b.time).filter((m,i,arr)=>i===0||arr[i-1].time!==m.time);
        sm.candle.setMarkers(markers);
        _updateSmcPool(smc, lastTime);
        setSnapshot(null);

      } else {
        const pool = smcPool.current;
        if (pool) [...pool.obHighPool,...pool.obLowPool,...pool.fvgTopPool,...pool.fvgBotPool].forEach(s=>s.applyOptions({visible:false}));
        setSmcData(null);
        const { indicators, snapshot: snap, signals } = data;
        setSnapshot(snap);
        if (overlays.ema20) sm.ema20.setData(indicators.ema20||[]); else sm.ema20.setData([]);
        if (overlays.ema50) sm.ema50.setData(indicators.ema50||[]); else sm.ema50.setData([]);
        if (overlays.vwap)  sm.vwap.setData(indicators.vwap||[]);
        if (overlays.bb)    { sm.bbu.setData(indicators.bb_upper||[]); sm.bbl.setData(indicators.bb_lower||[]); }
        else                { sm.bbu.setData([]); sm.bbl.setData([]); }
        sm.rsi.setData(indicators.rsi14||[]);

        const markers = (signals||[]).map(s=>({
          time:s.time, position:s.action==='buy'?'belowBar':'aboveBar',
          color:s.action==='buy'?'#3fb950':'#f85149',
          shape:s.action==='buy'?'arrowUp':'arrowDown',
          text:`${s.action.toUpperCase()} | ${s.reason}`, size:3,
        }));
        sm.candle.setMarkers(markers);
      }

      if (decRes.ok) { const d = await decRes.json(); setDecisions(d.slice().reverse().slice(0, 50)); }
      if (histRes.ok) setTradeHistory(await histRes.json());
      setBotStatus('active');
    } catch (e) {
      console.error('[fetchMain]', e);
      if (currentAssetRef.current === a) setBotStatus('offline');
    } finally {
      fetchingRef.current = false;
    }
  }, [_updateSmcPool, overlays]);

  useEffect(() => {
    fetchMain();
    const id = setInterval(fetchMain, 15000);
    return () => clearInterval(id);
  }, [fetchMain, asset, strategy, account]);

  /* ─── LIVE TICK ─── */
  useEffect(() => {
    let mounted = true;
    const poll = async () => {
      if (!mounted) return;
      const a = currentAssetRef.current;
      try {
        const r = await fetch(`${API}/tick/${a}`);
        if (!r.ok || !mounted) return;
        const tick = await r.json();
        if (currentAssetRef.current !== a) return;
        setLiveTick(tick);
        const sm = series.current;
        if (sm.candle && tick.time) sm.candle.update({ time:tick.time, open:tick.open, high:tick.high, low:tick.low, close:tick.close, volume:tick.volume });
      } catch (_) {}
    };
    poll();
    const id = setInterval(poll, 3000);
    return () => { mounted = false; clearInterval(id); };
  }, [asset]);

  /* ─── Account Actions ─── */
  const handleReset = async (name) => {
    if (!confirm(`Reset "${name}" to starting balance? All trades will be erased.`)) return;
    await fetch(`${API}/accounts/${name}/reset`, { method: 'POST' });
    fetchAccounts();
    if (name === account) fetchMain();
  };

  const handleDelete = async (name) => {
    if (!confirm(`Delete account "${name}"?`)) return;
    await fetch(`${API}/accounts/${name}`, { method: 'DELETE' });
    if (account === name) setAccount('default');
    fetchAccounts();
  };

  const handleCreate = async (body) => {
    await fetch(`${API}/accounts`, { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body) });
    fetchAccounts();
  };

  const handleSaveStrategy = async (cfg) => {
    await fetch(`${API}/accounts/${account}/strategy`, {
      method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify(cfg),
    });
    setStrategyConfig(cfg);
    fetchMain();
  };

  /* ─── Load strategy config when account changes ─── */
  useEffect(() => {
    fetch(`${API}/accounts/${account}/strategy`)
      .then(r => r.json()).then(setStrategyConfig).catch(() => {});
  }, [account]);

  /* ─── Derived display values ─── */
  const snap        = snapshot || {};
  const isSmc       = strategy === 'smc';
  const regime      = snap.regime || 'range';
  const rColor      = REGIME_COLORS[regime] || '#8b949e';
  const sc          = snap.entry_score ?? 0;
  const indSignal   = snap.indicator_signal || 'hold';
  const indVotes    = snap.indicator_votes || {};
  const indDetails  = snap.indicator_details || {};
  const tradeable   = snap.tradeable ?? false;
  const liveClose   = liveTick?.close;
  const openPos     = Object.entries((metrics ? {} : {}));  // from positions endpoint
  const equity      = metrics?.equity ?? metrics?.cash ?? 10000;
  const pnl         = metrics?.realized_pnl ?? 0;
  const cash        = metrics?.cash ?? 10000;
  const startBal    = metrics?.starting_balance ?? 10000;
  const retPct      = ((equity - startBal) / startBal * 100);
  const smc         = smcData || {};
  const smcStruct   = smc.structure || 'neutral';
  const smcSignal   = smc.signal || 'hold';

  return (
    <div className="app">
      {showNewAcc && <NewAccountModal onClose={() => setShowNewAcc(false)} onCreate={handleCreate} />}

      {/* ── TOPBAR ── */}
      <header className="topbar">
        <div className="topbar-left">
          <span className="brand-dot" />
          <span className="brand-name">CryptoPaperBot</span>
          <span className={`pill ${botStatus}`}>
            {botStatus === 'active' ? '● LIVE' : botStatus === 'offline' ? '● OFFLINE' : '● CONNECTING'}
          </span>
          <div className="live-ticker">
            <span className="live-asset">{asset}</span>
            <span className="live-price">{liveClose ? fmtPrice(liveClose) : '…'}</span>
            {liveTick && <span className="live-sub">{liveTick.progress_pct?.toFixed(0)}% bar</span>}
          </div>
        </div>
        <div className="topbar-right">
          {/* Account selector */}
          <div className="acc-select-row">
            <select className="acc-select" value={account} onChange={e => setAccount(e.target.value)}>
              {accounts.map(a => (
                <option key={a.name} value={a.name}>{a.display_name || a.name}</option>
              ))}
            </select>
          </div>
          {[
            ['Equity',  fmtUSD(equity), ''],
            ['P&L',     `${pnl >= 0 ? '+' : ''}${fmtUSD(pnl)}`, pnl >= 0 ? 'pos' : 'neg'],
            ['Return',  fmtPct(retPct), retPct >= 0 ? 'pos' : 'neg'],
            ['Trades',  metrics?.total_trades ?? 0, ''],
          ].map(([label, val, cls]) => (
            <div key={label} className="tstat">
              <div className="tstat-label">{label}</div>
              <div className={`tstat-val ${cls}`}>{val}</div>
            </div>
          ))}
        </div>
      </header>

      <div className="layout">
        {/* ── CHART COLUMN ── */}
        <div className="chart-col">
          <div className="chart-controls">
            <div className="asset-tabs">
              {ASSETS.map(a => (
                <button key={a} className={`tab ${a === asset ? 'active' : ''}`} onClick={() => setAsset(a)}>{a}</button>
              ))}
            </div>
            <div className="controls-right">
              <div className="strat-toggle">
                <button className={`strat-btn ${!isSmc ? 'active' : ''}`} onClick={() => setStrategy('traditional')}>📊 Traditional</button>
                <button className={`strat-btn smc ${isSmc ? 'active' : ''}`} onClick={() => setStrategy('smc')}>🧠 SMC</button>
              </div>
              {!isSmc && (
                <div className="overlay-toggles">
                  {Object.entries({ EMA20:'ema20', EMA50:'ema50', VWAP:'vwap', BB:'bb', RSI:'rsi' }).map(([label, key]) => (
                    <button key={key} className={`ovr-btn ${overlays[key] ? 'on' : ''}`}
                      onClick={() => setOverlays(p => ({ ...p, [key]: !p[key] }))}>
                      {label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="main-chart" ref={mainContainerRef} />
          <div className="rsi-chart" ref={rsiContainerRef}>
            {isSmc ? (
              <div className="smc-rsi-overlay">
                <span style={{ color: smcStruct === 'bullish' ? '#3fb950' : smcStruct === 'bearish' ? '#f85149' : '#8b949e', fontWeight: 700 }}>{smcStruct.toUpperCase()} STRUCTURE</span>
                {smc.premium_discount && <><span className="sep">·</span><span style={{ color: smc.premium_discount === 'premium' ? '#f85149' : smc.premium_discount === 'discount' ? '#3fb950' : '#8b949e' }}>{smc.premium_discount.toUpperCase()}</span></>}
                {smc.bos_choch && <span className="bos-badge">{smc.bos_choch.replace('_', ' ').toUpperCase()}</span>}
              </div>
            ) : <div className="rsi-label-overlay">RSI(14)</div>}
          </div>

          {/* Signal banner */}
          <div className="signal-banner" style={{ borderTopColor: rColor }}>
            {!isSmc ? (
              <>
                <span style={{ color: rColor, fontWeight: 700 }}>{regime.replace('_',' ')}</span>
                <span className="sep">·</span>
                <span>Score <b style={{ color: sc>=70?'#3fb950':sc>=50?'#ffa600':'#f85149' }}>{sc.toFixed(0)}/100</b></span>
                <span className="sep">·</span>
                <span>Signal <b style={{ color: indSignal==='buy'?'#3fb950':indSignal==='sell'?'#f85149':'#8b949e' }}>{indSignal.toUpperCase()}</b></span>
                <span className="sep">·</span>
                <span>RSI <b style={{ color: snap.rsi14>70?'#f85149':snap.rsi14<30?'#3fb950':'#8b949e' }}>{snap.rsi14}</b></span>
                <span className="sep">·</span>
                <span>VWAP <b style={{ color: snap.close>snap.vwap?'#3fb950':'#f85149' }}>{fmtPrice(snap.vwap)}</b></span>
                <span className="sep">·</span>
                <span>ATR <b>{snap.atr_pct}%</b></span>
              </>
            ) : (
              <>
                <span style={{ color: smcStruct==='bullish'?'#3fb950':smcStruct==='bearish'?'#f85149':'#8b949e', fontWeight:700 }}>
                  {smcStruct.toUpperCase()} STRUCTURE
                </span>
                <span className="sep">·</span>
                <span>OBs: <b>{smc.order_blocks?.length??0}</b></span>
                <span className="sep">·</span>
                <span>FVGs: <b>{smc.fair_value_gaps?.length??0}</b></span>
                <span className="sep">·</span>
                <span>Signal: <b style={{ color: smcSignal==='buy'?'#3fb950':smcSignal==='sell'?'#f85149':'#8b949e' }}>{smcSignal.toUpperCase()}</b></span>
              </>
            )}
          </div>
        </div>

        {/* ── RIGHT PANEL ── */}
        <aside className="right-panel">
          {/* Panel tabs */}
          <div className="panel-tabs">
            {[
              ['analysis', '📊 Analysis'],
              ['accounts', '💼 Accounts'],
              ['strategy', '⚙ Strategy'],
              ['trades',   '📋 Trades'],
            ].map(([key, label]) => (
              <button key={key} className={`ptab ${activePanel === key ? 'active' : ''}`} onClick={() => setActivePanel(key)}>
                {label}
              </button>
            ))}
          </div>

          {/* ─── ANALYSIS PANEL ─── */}
          {activePanel === 'analysis' && !isSmc && (
            <section className="card">
              <div className="card-head">
                <span>Bot Decision — {asset}</span>
                <span className={`signal-pill ${indSignal}`}>{indSignal.toUpperCase()}</span>
              </div>

              {/* Plain-English explanation */}
              <div className={`decision-box ${tradeable ? indSignal : 'hold'}`}>
                {tradeable && indSignal === 'buy'  && `▲ BUY — ${snap.indicator_reason || 'indicators bullish'}`}
                {tradeable && indSignal === 'sell' && `▼ SELL — ${snap.indicator_reason || 'indicators bearish'}`}
                {!tradeable && indSignal !== 'hold' && (
                  <>⏸ Signal: {indSignal} — but score {sc.toFixed(0)}/100 below {snap.strategy_config?.threshold ?? 70}<br/><small>Strategy needs {snap.strategy_config?.threshold ?? 70} to trade</small></>
                )}
                {(indSignal === 'hold' || !indSignal) && (
                  <>⏸ Holding — {snap.indicator_reason || 'no indicator agreement'}<br/><small>Waiting for all configured indicators to agree</small></>
                )}
              </div>

              {/* Per-indicator breakdown */}
              <div className="section-label">Indicator Breakdown</div>
              <div className="ind-list">
                {Object.entries(indDetails).map(([id, d]) => (
                  <IndicatorVoteRow key={id} id={id} vote={d.vote} explanation={d.explanation} />
                ))}
                {Object.keys(indDetails).length === 0 && (
                  <div className="empty">No indicators configured. Set up your strategy in the ⚙ Strategy tab.</div>
                )}
              </div>

              {/* Voting mode explainer */}
              {snap.strategy_config && (
                <div className="voting-mode-info">
                  Mode: <b>{snap.strategy_config.mode?.replace(/_/g,' ')}</b>
                  {snap.strategy_config.mode === 'all_must_agree' && ' — every indicator must agree to trade'}
                  {snap.strategy_config.mode === 'majority' && ' — majority of indicators must agree'}
                  {snap.strategy_config.mode === 'any_agrees' && ' — any single indicator can trigger a trade'}
                </div>
              )}

              {/* Market context */}
              <div className="section-label" style={{marginTop:'0.6rem'}}>Market Context</div>
              <div className="ctx-grid">
                <div className="ctx-item"><div className="ctx-l">Regime</div><div className="ctx-v" style={{color:rColor}}>{regime.replace(/_/g, ' ')}</div></div>
                <div className="ctx-item"><div className="ctx-l">RSI</div><div className="ctx-v" style={{color:snap.rsi14>70?'#f85149':snap.rsi14<30?'#3fb950':'#8b949e'}}>{snap.rsi14}</div></div>
                <div className="ctx-item"><div className="ctx-l">MACD</div><div className="ctx-v" style={{color:snap.macd_hist>=0?'#3fb950':'#f85149'}}>{snap.macd_hist>=0?'+':''}{snap.macd_hist}</div></div>
                <div className="ctx-item"><div className="ctx-l">ADX</div><div className="ctx-v" style={{color:snap.adx>20?'#ffa600':'#8b949e'}}>{snap.adx}</div></div>
                <div className="ctx-item"><div className="ctx-l">Price</div><div className="ctx-v">{fmtPrice(snap.close)}</div></div>
                <div className="ctx-item"><div className="ctx-l">VWAP</div><div className="ctx-v" style={{color:snap.close>snap.vwap?'#3fb950':'#f85149'}}>{fmtPrice(snap.vwap)}</div></div>
                <div className="ctx-item"><div className="ctx-l">ATR</div><div className="ctx-v">{snap.atr_pct}%</div></div>
                <div className="ctx-item"><div className="ctx-l">Score</div><div className="ctx-v" style={{color:sc>=70?'#3fb950':sc>=50?'#ffa600':'#f85149'}}>{sc.toFixed(0)}/100</div></div>
              </div>
            </section>
          )}

          {/* ─── SMC ANALYSIS ─── */}
          {activePanel === 'analysis' && isSmc && (
            <section className="card">
              <div className="card-head">
                <span>SMC Analysis — {asset}</span>
                <span className={`signal-pill ${smcSignal}`}>{smcSignal.toUpperCase()}</span>
              </div>
              <div className={`decision-box ${smcSignal}`}>
                {smcSignal === 'buy'  && `▲ BUY — ${smc.reason?.replace(/_/g,' ')}`}
                {smcSignal === 'sell' && `▼ SELL — ${smc.reason?.replace(/_/g,' ')}`}
                {smcSignal === 'hold' && <>⏸ Waiting for price to enter an Order Block or FVG<br/><small>{smc.reason?.replace(/_/g,' ')}</small></>}
              </div>
              <div className="ctx-grid">
                <div className="ctx-item"><div className="ctx-l">Structure</div><div className="ctx-v" style={{color:smcStruct==='bullish'?'#3fb950':smcStruct==='bearish'?'#f85149':'#8b949e'}}>{smcStruct}</div></div>
                <div className="ctx-item"><div className="ctx-l">Zone</div><div className="ctx-v" style={{color:smc.premium_discount==='discount'?'#3fb950':smc.premium_discount==='premium'?'#f85149':'#8b949e'}}>{smc.premium_discount||'—'}</div></div>
                <div className="ctx-item"><div className="ctx-l">BOS/CHoCH</div><div className="ctx-v" style={{color:'#ffa600'}}>{smc.bos_choch||'none'}</div></div>
                <div className="ctx-item"><div className="ctx-l">OBs</div><div className="ctx-v">{smc.order_blocks?.length??0}</div></div>
                <div className="ctx-item"><div className="ctx-l">FVGs</div><div className="ctx-v">{smc.fair_value_gaps?.length??0}</div></div>
                <div className="ctx-item"><div className="ctx-l">Swing Hi/Lo</div><div className="ctx-v">{smc.swing_highs?.length??0}/{smc.swing_lows?.length??0}</div></div>
              </div>
            </section>
          )}

          {/* ─── ACCOUNTS PANEL ─── */}
          {activePanel === 'accounts' && (
            <section className="card">
              <div className="card-head">
                <span>💼 Paper Accounts</span>
                <button className="add-acc-btn" onClick={() => setShowNewAcc(true)}>+ New</button>
              </div>
              <div className="acc-list">
                {accounts.map(acc => (
                  <AccountCard key={acc.name} acc={acc} active={acc.name === account}
                    onSelect={() => setAccount(acc.name)}
                    onReset={() => handleReset(acc.name)}
                    onDelete={() => handleDelete(acc.name)} />
                ))}
                {accounts.length === 0 && <div className="empty">Loading accounts…</div>}
              </div>
            </section>
          )}

          {/* ─── STRATEGY PANEL ─── */}
          {activePanel === 'strategy' && (
            <section className="card">
              <StrategyPanel config={strategyConfig} onSave={handleSaveStrategy} />
            </section>
          )}

          {/* ─── TRADE HISTORY ─── */}
          {activePanel === 'trades' && (
            <section className="card activity-card">
              <div className="card-head"><span>📋 Trade History — {account}</span></div>
              <div className="activity-list">
                {tradeHistory.length === 0 && <div className="empty">No trades yet. Bot is analyzing the market…</div>}
                {tradeHistory.map((t, i) => (
                  <div key={i} className={`act-item ${t.side === 'buy' ? 'buy' : t.side === 'sell' ? 'sell' : t.pnl != null ? (t.pnl >= 0 ? 'buy' : 'sell') : 'hold'}`}>
                    <div className="act-row">
                      <span className="act-asset">{t.asset}</span>
                      <span className={`act-badge ${t.side}`}>{t.side?.toUpperCase()}</span>
                    </div>
                    <div className="act-sub">
                      {fmtPrice(t.price)} · ${t.notional?.toFixed(2)}
                      {t.pnl != null && <span style={{color: t.pnl>=0?'#3fb950':'#f85149', marginLeft:'0.5rem'}}>{t.pnl>=0?'+':''}{t.pnl?.toFixed(2)} PnL</span>}
                      {t.exit_reason && <span style={{color:'#8b949e', marginLeft:'0.4rem'}}>· {t.exit_reason}</span>}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Activity - always show below main panel */}
          {activePanel === 'analysis' && (
            <section className="card activity-card">
              <div className="card-head"><span>⚡ Activity</span><span className="card-sub">{decisions.length} events</span></div>
              <div className="activity-list">
                {decisions.length === 0 && <div className="empty">Waiting for bot cycle…</div>}
                {decisions.slice(0, 30).map((d, i) => (
                  <div key={i} className={`act-item ${d.action||'hold'}`}>
                    <div className="act-row">
                      <span className="act-asset">{d.asset}</span>
                      <span className={`act-badge ${d.action||'hold'}`}>{(d.action||'HOLD').toUpperCase()}</span>
                    </div>
                    <div className="act-sub">
                      {d.blocked_reason ? `⚠ ${d.blocked_reason.replace(/_/g,' ')}` :
                        d.fill?.status === 'filled' || d.fill?.status === 'partial_fill' ? `✓ Executed · score ${d.entry_score?.toFixed(0)} · ${d.regime}` :
                        `${d.regime??''} · score ${d.entry_score?.toFixed(0)??'?'}`}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
