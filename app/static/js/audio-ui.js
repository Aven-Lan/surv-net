/* SURV-NET front-end: audio, alerts, instruction modal, history charts, follow/2D UI. */
  // ===== 声音与语音 =====
  var audioCtx = null, soundOn = true, redLoop = null, sosLoop = null, redOn = false, sosOn = false;
  var sosFlip = false, prevAlertSoundKeys = {}, zhVoice = null;
  var SILENT_NAMES = {'浓雾':1,'沙尘暴':1};

  function ensureAudio(){
    if (!audioCtx){
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      try { audioCtx = new AC(); } catch(e){ audioCtx = null; return; }
    }
    if (audioCtx.state === 'suspended'){ try { audioCtx.resume(); } catch(e){} }
  }
  document.addEventListener('pointerdown', ensureAudio, {passive:true});
  document.addEventListener('keydown', ensureAudio);

  function tone(freq, dur, type, vol, when, slideTo){
    if (!soundOn || !audioCtx) return;
    try {
      var t0 = audioCtx.currentTime + (when || 0);
      var o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = type || 'sine';
      o.frequency.setValueAtTime(freq, t0);
      if (slideTo) o.frequency.exponentialRampToValueAtTime(Math.max(40, slideTo), t0 + dur);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.linearRampToValueAtTime(vol || 0.15, t0 + 0.012);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
      o.connect(g); g.connect(audioCtx.destination);
      o.start(t0); o.stop(t0 + dur + 0.04);
    } catch(e){}
  }
  function soundBlue(){ tone(1046.5, 0.2, 'sine', 0.16); }
  function soundYellow(){ tone(660, 0.14, 'triangle', 0.16, 0); tone(880, 0.18, 'triangle', 0.16, 0.16); }
  function soundOrange(){ tone(760, 0.1, 'square', 0.11, 0); tone(760, 0.1, 'square', 0.11, 0.16); tone(760, 0.1, 'square', 0.11, 0.32); }
  function soundRedBurst(){ tone(1250, 0.65, 'sawtooth', 0.16, 0, 650); }
  function redTick(){ tone(1700, 0.035, 'square', 0.07, 0); tone(1700, 0.035, 'square', 0.07, 0.08); }
  function sosTick(){
    sosFlip = !sosFlip;
    tone(sosFlip ? 1320 : 900, 0.34, 'sawtooth', 0.20, 0, sosFlip ? 900 : 1320);
  }
  function startRedLoop(){ if (!redLoop) redLoop = setInterval(redTick, 190); }
  function stopRedLoop(){ if (redLoop){ clearInterval(redLoop); redLoop = null; } }
  function startSosLoop(){ if (!sosLoop){ sosTick(); sosLoop = setInterval(sosTick, 420); } }
  function stopSosLoop(){ if (sosLoop){ clearInterval(sosLoop); sosLoop = null; } }

  function pickZhVoice(){
    if (!('speechSynthesis' in window)) return;
    try {
      var vs = speechSynthesis.getVoices() || [];
      for (var i = 0; i < vs.length; i++){
        var v = vs[i];
        if (/zh|Chinese|中文|普通话/i.test((v.lang || '') + ' ' + (v.name || ''))){ zhVoice = v; return; }
      }
    } catch(e){}
  }
  if ('speechSynthesis' in window){
    pickZhVoice();
    speechSynthesis.onvoiceschanged = pickZhVoice;
  }
  function speechName(name){
    var m = {'低氧/高反':'高反','山洪风险':'山洪','地质灾害风险':'地质灾害','中暑风险':'中暑',
             '雷击风险':'雷击','雪崩风险':'雪崩','猛兽逼近':'猛兽','火山活动':'火山',
             '穿戴低电量':'低电量','跌倒后失能':'跌倒失能'};
    return m[name] || name;
  }
  function speak(text){
    if (!soundOn || !text || !('speechSynthesis' in window)) return;
    try {
      speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(text);
      u.lang = 'zh-CN'; u.rate = 1.05; u.pitch = 1.0; u.volume = 0.95;
      if (zhVoice) u.voice = zhVoice;
      avatarSpeakingUntil = performance.now() / 1000 + Math.min(5.0, 0.8 + String(text).length * 0.13);
      speechSynthesis.speak(u);
    } catch(e){}
  }
  function setSound(on){
    soundOn = !!on;
    var b = document.getElementById('soundBtn');
    if (b) b.textContent = soundOn ? '🔊' : '🔇';
    if (!soundOn){
      stopRedLoop(); stopSosLoop(); redOn = false; sosOn = false;
      try { if ('speechSynthesis' in window) speechSynthesis.cancel(); } catch(e){}
    } else {
      ensureAudio();
      updateAudio(lastST);
    }
  }
  function updateAudio(st){
    if (!st || st.error || !soundOn) return;
    var alerts = st.alerts || [];
    var sos = !!(st.collapsed || (st.wearable && st.wearable.sos) || st.manual_sos);
    var redAudible = alerts.some(function(a){ return a.level >= 4 && !SILENT_NAMES[a.name]; });
    var nextKeys = {}, topNew = null;
    alerts.forEach(function(a){ if (a.level >= 1) nextKeys[a.name + '|' + a.level] = 1; });
    alerts.forEach(function(a){
      if (a.level >= 1 && !SILENT_NAMES[a.name] && !prevAlertSoundKeys[a.name + '|' + a.level]){
        if (!topNew || a.level > topNew.level) topNew = a;
      }
    });
    prevAlertSoundKeys = nextKeys;
    if (topNew){
      if (topNew.level === 1) soundBlue();
      else if (topNew.level === 2) soundYellow();
      else if (topNew.level === 3) soundOrange();
      if (topNew.level >= 3) speak(speechName(topNew.name));
    }
    var wantRed = redAudible && !sos;
    if (sos){
      if (redOn){ redOn = false; stopRedLoop(); }
      if (!sosOn){ sosOn = true; startSosLoop(); }
    } else {
      if (sosOn){ sosOn = false; stopSosLoop(); }
      if (wantRed){
        if (!redOn){ redOn = true; soundRedBurst(); startRedLoop(); }
      } else if (redOn){ redOn = false; stopRedLoop(); }
    }
  }

  var prevBlue = {};
  function showAlerts(st){
    if (!st) return;
    var sticky = document.getElementById('stickyAlerts');
    var box = document.getElementById('toastbox');
    if (!sticky || !box) return;
    var alerts = st.alerts || [];
    var html = '';
    var blueNow = {};
    alerts.forEach(function(a){
      if (a.level >= 2){
        if (a.name === '已倒下') return;
        html += '<div class="alertitem l' + a.level + '">【' + ['','蓝','黄','橙','红'][a.level] + '】' + a.name + ' — ' + a.msg + '</div>';
      } else if (a.level === 1){
        var key = a.name + '|' + a.msg;
        blueNow[key] = 1;
        if (!prevBlue[key]){
          var el = document.createElement('div');
          el.className = 'alertitem l1';
          el.textContent = '【蓝】' + a.name + ' — ' + a.msg;
          box.appendChild(el);
          (function(node){ setTimeout(function(){ if (node.parentNode) node.parentNode.removeChild(node); }, 5000); })(el);
        }
      }
    });
    prevBlue = blueNow;
    if (st.collapsed){
      html = '<div class="alertitem sos">🆘 SOS · 已倒下：' + st.collapsed.cause + '（' + st.collapsed.detail + '）· 等待救援</div>' + html;
    }
    sticky.innerHTML = html;
    updateAudio(st);
  }

  var instrCur = null, instrPage = 0, instrKey = null, instrModalCritical = false;
  function renderInstrPage(){
    if (!instrCur) return;
    var pages = instrCur.pages || [];
    var i = Math.max(0, Math.min(pages.length - 1, instrPage));
    var pg = pages[i] || {title: '', lines: []};
    document.getElementById('im-title').textContent = pg.title || '';
    document.getElementById('im-body').innerHTML = (pg.lines || []).map(function(l){ return '<div>' + l + '</div>'; }).join('');
    document.getElementById('im-step').textContent = (i + 1) + ' / ' + pages.length;
    var dots = document.getElementById('im-dots');
    dots.innerHTML = pages.map(function(_, k){ return '<span class="im-dot' + (k === i ? ' on' : '') + '"></span>'; }).join('');
  }
  function openInstr(ins, critical){
    instrCur = ins; instrPage = 0; instrModalCritical = !!critical;
    document.getElementById('im-icon').textContent = ins.icon || '🧭';
    var yes = document.getElementById('imYes');
    if (yes) yes.textContent = critical ? '知道了' : '关闭';
    document.getElementById('instrModal').classList.add('show');
    renderInstrPage();
  }
  function closeInstr(){
    instrModalCritical = false;
    document.getElementById('instrModal').classList.remove('show');
  }
  var CHART_DEFS = [
    {title:'心率', unit:' bpm', series:[{key:'hr', color:'#4aa8ff'}]},
    {title:'血氧', unit:' %', series:[{key:'spo2', color:'#35e08a'}], fixedMin:50, fixedMax:100},
    {title:'体温', unit:' ℃', series:[{key:'body_temp', color:'#ffd23a'}]},
    {title:'水分 / 能量', unit:' %', series:[{key:'hydration', color:'#4aa8ff', label:'水分'},{key:'energy', color:'#ff8a3c', label:'能量'}], fixedMin:0, fixedMax:100},
    {title:'雨强', unit:' mm/h', series:[{key:'rain_rate', color:'#7fd3ff'}]},
    {title:'环境温度', unit:' ℃', series:[{key:'temp', color:'#ff9f6b'}]}
  ];
  var lastHistorySamples = [];
  function hmText(h){
    var hh = Math.floor(h || 0), mm = Math.round(((h || 0) - hh) * 60);
    if (mm >= 60){ hh += 1; mm -= 60; }
    return ('0' + (hh % 24)).slice(-2) + ':' + ('0' + mm).slice(-2);
  }
  function dayTimeText(t, h){ return 'D' + (Math.floor((t || 0) / 1440) + 1) + ' ' + hmText(h); }
  function fmtNum(v){ return (Math.abs(v) >= 100 ? Math.round(v) : Math.round(v * 10) / 10).toString(); }
  function escText(s){ return String(s == null ? '' : s).replace(/[&<>"]/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); }
  function chartCardHTML(cfg){
    var all = lastHistorySamples.slice(-360);
    if (!all.length){
      return '<div class="chartcard"><div class="charthead"><div class="charttitle">' + cfg.title + '</div></div><div class="chartlegend">暂无历史数据</div></div>';
    }
    var vals = [];
    var maxT = all[0].t, minT = all[0].t;
    var last = all[all.length - 1];
    for (var i = 0; i < all.length; i++){
      if (all[i].t < minT) minT = all[i].t;
      if (all[i].t > maxT) maxT = all[i].t;
      for (var k = 0; k < cfg.series.length; k++){
        var v = all[i][cfg.series[k].key];
        if (typeof v === 'number' && isFinite(v)) vals.push(v);
      }
    }
    if (!vals.length) return '<div class="chartcard"><div class="charthead"><div class="charttitle">' + cfg.title + '</div></div><div class="chartlegend">暂无历史数据</div></div>';
    var ymin, ymax;
    if (cfg.fixedMin !== undefined){ ymin = cfg.fixedMin; ymax = cfg.fixedMax; }
    else {
      ymin = Math.min.apply(null, vals); ymax = Math.max.apply(null, vals);
      var pad = Math.max((ymax - ymin) * 0.12, 0.5);
      ymin -= pad; ymax += pad;
    }
    if (ymax <= ymin) ymax = ymin + 1;
    var W = 316, H = 100, L = 34, R = 6, T = 6, B = 18;
    var span = Math.max(1, maxT - minT);
    function px(t){ return L + (t - minT) / span * (W - L - R); }
    function py(v){ return T + (1 - (v - ymin) / (ymax - ymin)) * (H - T - B); }
    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="xMidYMid meet">';
    var ticks = [ymin, (ymin + ymax) / 2, ymax];
    for (var ti = 0; ti < ticks.length; ti++){
      var gy = py(ticks[ti]);
      svg += '<line x1="' + L + '" y1="' + gy + '" x2="' + (W - R) + '" y2="' + gy + '" stroke="#1c2a44" stroke-width="1"/>';
      svg += '<text x="' + (L - 3) + '" y="' + (gy + 3) + '" text-anchor="end" class="chartaxis">' + escText(fmtNum(ticks[ti])) + '</text>';
    }
    var valText = cfg.series.map(function(se){
      var v = last[se.key];
      return (se.label ? se.label + ' ' : '') + (typeof v === 'number' ? fmtNum(v) + cfg.unit : '—');
    }).join(' · ');
    if (cfg.series.length > 1){
      svg += '<text x="' + L + '" y="' + (T + 8) + '" class="chartaxis">' + cfg.series.map(function(se){ return se.label || se.key; }).join(' / ') + '</text>';
    }
    for (var si = 0; si < cfg.series.length; si++){
      var se = cfg.series[si], pts = [], lastPt = null;
      for (var j = 0; j < all.length; j++){
        var vv = all[j][se.key];
        if (typeof vv === 'number' && isFinite(vv)){
          var p = px(all[j].t) + ',' + py(vv);
          pts.push(p); lastPt = [px(all[j].t), py(vv)];
        }
      }
      if (pts.length){
        svg += '<polyline points="' + pts.join(' ') + '" fill="none" stroke="' + se.color + '" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>';
        if (lastPt) svg += '<circle cx="' + lastPt[0] + '" cy="' + lastPt[1] + '" r="2" fill="' + se.color + '"/>';
      }
    }
    svg += '<text x="' + L + '" y="' + (H - 4) + '" class="chartaxis">' + escText(dayTimeText(all[0].t, all[0].hour)) + '</text>';
    svg += '<text x="' + (W - R) + '" y="' + (H - 4) + '" text-anchor="end" class="chartaxis">' + escText(dayTimeText(last.t, last.hour)) + '</text>';
    svg += '</svg>';
    return '<div class="chartcard"><div class="charthead"><div class="charttitle">' + cfg.title + '</div><div class="chartval">' + escText(valText) + '</div></div>' + svg + '</div>';
  }
  function renderHistory(data){
    var samples = data.samples || [], events = data.events || [];
    lastHistorySamples = samples;
    document.getElementById('charts').innerHTML = CHART_DEFS.map(chartCardHTML).join('') || '<div class="chartlegend">暂无历史数据</div>';
    var kindMap = {alert:'告警', camp:'扎营', dawn:'天亮', goal:'终点', wake:'起身', water:'取水'};
    var ev = events.slice(-100).reverse().map(function(e){
      var lvl = Math.max(0, Math.min(4, e.level || 0));
      return '<div class="evtitem l' + lvl + '"><div class="em">' + escText(dayTimeText(e.t, e.hour)) + ' · ' + (kindMap[e.type] || '事件') + '</div><div class="ex">' + escText(e.msg || '') + '</div></div>';
    }).join('');
    document.getElementById('events').innerHTML = ev || '<div class="chartlegend">暂无事件</div>';
  }
  function loadHistory(){
    var panel = document.getElementById('p-charts');
    if (!panel || !panel.classList.contains('show')) return;
    fetch('/api/history').then(function(r){ return r.json(); }).then(function(data){
      if (data && !data.error) renderHistory(data);
    }).catch(function(){});
  }

  function heightAtY(T, x, y){
    var M = T.meta, N = M.size, Hh = T.height, MN = M.elev_min, CE = M.cell_m, VX = 1.6;
    var x0 = Math.max(0, Math.min(N - 2, Math.floor(x)));
    var y0 = Math.max(0, Math.min(N - 2, Math.floor(y)));
    var fx = Math.max(0, Math.min(1, x - x0)), fy = Math.max(0, Math.min(1, y - y0));
    var h00 = Hh[y0*N+x0], h10 = Hh[y0*N+x0+1], h01 = Hh[(y0+1)*N+x0], h11 = Hh[(y0+1)*N+x0+1];
    var h = h00*(1-fx)*(1-fy) + h10*fx*(1-fy) + h01*(1-fx)*fy + h11*fx*fy;
    return (h - MN) / CE * VX;
  }
  function setFP(on){
    fpMode = !!on;
    if (fpMode){ followAng = null; followLook = null; followSnap = true; }
    if (controls) controls.enabled = !fpMode;
    // Leaving follow mode pivots the free camera around the character, so the
    // player, route and (when orbited) the character's front can be inspected.
    if (!fpMode && controls && avatarRoot){
      var _p = avatarRoot.position;
      controls.target.set(_p.x, _p.y + 2.1, _p.z);
    }
    var b = document.getElementById('btnFP');
    if (b){ if (fpMode) b.classList.add('on'); else b.classList.remove('on'); }
    var h = document.getElementById('followHud');
    if (h) h.classList.toggle('show', fpMode);
    updateFollowHud(lastST);
  }
  function avatarSpeechLine(){
    var st = lastST, now = performance.now() / 1000;
    if (!st) return '先看看周围。';
    if (st.collapsed) return '我走不动了……';
    if (now < avatarGreetUntil || (st.instruction && st.instruction.op === 'arrived')) return '我到了。';
    if (st.camping) return '天快黑了，先扎营吧。';
    if (st.water_detour) return '我先去找点水。';
    if (avatarSad > 0.5) return '有点累了，歇一会儿。';
    return '继续走吧。';
  }
  function speakAvatarLine(){
    if (!soundOn) setSound(true);
    speak(avatarSpeechLine());
  }
  function silenceAvatar(){
    try { if ('speechSynthesis' in window) speechSynthesis.cancel(); } catch(e){}
    avatarSpeakingUntil = 0;
  }

  function updateFollowHud(st){
    var h = document.getElementById('followHud');
    if (!h || !st) return;
    var ins = st.instruction || {};
    h.textContent = '🎥 跟随视角' + (ins.heading ? ' · 朝向 ' + ins.heading + '（' + (ins.bearing || 0) + '°）' : '');
  }
  function update2D(st){
    if (!lastT || !st) return;
    var r = lastT.route || [];
    var poly = document.getElementById('v2d-route');
    if (poly && r.length){
      poly.setAttribute('points', r.map(function(p){ return p[0] + ',' + p[1]; }).join(' '));
      var g = r[r.length - 1];
      document.getElementById('v2d-goal').setAttribute('cx', g[0]);
      document.getElementById('v2d-goal').setAttribute('cy', g[1]);
    }
    var wg = document.getElementById('v2d-water');
    if (wg){
      while (wg.firstChild) wg.removeChild(wg.firstChild);
      var NS = 'http://www.w3.org/2000/svg';
      (lastT.water_points || []).forEach(function(p, idx){
        var c = document.createElementNS(NS, 'circle');
        c.setAttribute('cx', p.x); c.setAttribute('cy', p.y); c.setAttribute('r', '3.2');
        c.setAttribute('fill', '#4aa8ff'); c.setAttribute('stroke', '#eaf6ff'); c.setAttribute('stroke-width', '1');
        var ti = document.createElementNS(NS, 'title');
        ti.textContent = '取水点 ' + (idx + 1);
        c.appendChild(ti);
        wg.appendChild(c);
      });
    }
    var me = document.getElementById('v2d-me');
    if (me){ me.setAttribute('cx', st.x); me.setAttribute('cy', st.y); }
  }

  var CRIT_BODY = {'已倒下':1,'SOS':1,'体温过低':1,'体温过高':1,'低氧/高反':1,'中暑风险':1,'心率过高':1,'脱水':1,'跌倒后失能':1,'失温风险':1};
  var instrCritKey = null;
  function critInstruction(st){
    var al = (st.alerts || []).filter(function(a){ return a.level >= 4 && CRIT_BODY[a.name]; });
    if (!al.length) return null;
    var a = al[0];
    var advice = {'体温过低':'立即保暖、避风、找庇护所，必要时下撤',
                  '体温过高':'立即遮阴、降温、补水',
                  '低氧/高反':'放慢动作、原地休息；血氧继续下降就下撤到低海拔',
                  '中暑风险':'遮阴、降温、补水，停止剧烈活动',
                  '心率过高':'停止运动，坐下休息，观察心率',
                  '脱水':'立即补水；没有水源就尽快去取水',
                  '已倒下':'已自动触发 SOS，保持静止等待救援',
                  'SOS':'已触发 SOS，等待救援'}[a.name] || '注意身体状态，必要时休息或求援';
    return {id: 'crit|' + a.name + '|' + a.level, icon: '⚠', level: a.level,
      pages: [{title: '身体警报', lines: [a.name, a.msg]},
              {title: '怎么办', lines: [advice]}]};
  }
  function showInstruction(st){
    var ins = st && st.instruction;
    if (!ins) return;
    if (!document.getElementById('instrModal').classList.contains('show')) instrCur = ins;
    var critIns = critInstruction(st);
    var show = null, key = null;
    var sosActive = !!(st.manual_sos || (st.wearable && st.wearable.sos));
    if (st.collapsed){
      show = ins;
      key = 'C|collapsed|' + st.collapsed.cause + '|' + st.collapsed.detail;
    } else if (sosActive){
      show = ins;
      key = 'C|sos|' + (st.manual_sos ? 'manual' : 'auto');
    } else if (critIns){
      show = critIns;
      key = 'C|' + critIns.id;
    }
    if (!show){
      instrCritKey = null;
      if (instrModalCritical && document.getElementById('instrModal').classList.contains('show')) closeInstr();
      return;
    }
    if (key === instrCritKey) return;
    instrCritKey = key;
    openInstr(show, true);
  }

  function updateScreen(st){
    if (!st || st.error) return;
    var hh = Math.floor(st.hour || 0), mm = Math.round(((st.hour || 0) - hh) * 60);
    var te = document.getElementById('ss-time');
    if (te) te.textContent = ('0' + hh).slice(-2) + ':' + ('0' + mm).slice(-2);
    var w = st.wearable || {};
    var el;
    el = document.getElementById('ss-batt'); if (el) el.textContent = '🔋 ' + Math.round(w.battery !== undefined ? w.battery : (st.battery || 0)) + '%';
    el = document.getElementById('ss-hr'); if (el) el.textContent = w.hr !== undefined ? w.hr : '--';
    el = document.getElementById('ss-spo2'); if (el) el.textContent = w.spo2 !== undefined ? w.spo2 : '--';
    el = document.getElementById('ss-temp'); if (el) el.textContent = w.body_temp !== undefined ? w.body_temp : '--';
    el = document.getElementById('ss-hyd'); if (el) el.textContent = w.hydration !== undefined ? w.hydration : '--';
    el = document.getElementById('ss-en'); if (el) el.textContent = w.energy !== undefined ? w.energy : '--';
    el = document.getElementById('ss-hydbar'); if (el) el.style.width = (w.hydration || 0) + '%';
    el = document.getElementById('ss-enbar'); if (el) el.style.width = (w.energy || 0) + '%';
    var alerts = st.alerts || [];
    var top = alerts.length ? alerts.reduce(function(a, b){ return (b.level > a.level) ? b : a; }) : null;
    el = document.getElementById('ss-alert');
    if (el){
      var col = ['#8fe3a8','#4aa8ff','#ffd23a','#ff8a3c','#ff3b30'][st.max_level || 0] || '#8fe3a8';
      el.style.color = col;
      if (st.collapsed) el.textContent = '✖ 已倒下：' + st.collapsed.cause;
      else if (top) el.textContent = '【' + ['','蓝','黄','橙','红'][top.level] + '】' + top.name;
      else el.textContent = '● 安全';
    }
    el = document.getElementById('ss-inst');
    if (el && st.instruction) el.textContent = st.instruction.action || '';
  }

  function renderEnv(st){
    var el = document.getElementById('env');
    showAlerts(st);
    showInstruction(st);
    lastST = st;
    update2D(st);
    if (fpMode) updateFollowHud(st);
    setPrecip(st);
    placeBeast(st);
    setSky(st.hour, st);
    if (!st || st.error){ el.textContent = '—'; return; }
    var hh = Math.floor(st.hour), mm = Math.round((st.hour - hh) * 60);
    var t = ('0' + hh).slice(-2) + ':' + ('0' + mm).slice(-2);
    var wb = st.wearable;
    function card(k, v){ return '<div class="env-card"><div class="k">' + k + '</div><div class="v">' + v + '</div></div>'; }
    function sec(title, body){ return '<div class="env-sec">' + title + '</div><div class="env-grid">' + body + '</div>'; }
    var html = '';
    html += sec('时间与位置',
      card('时间', t) + card('坐标', '(' + st.x + ', ' + st.y + ')') +
      card('海拔', st.elev + ' m') + card('光照', st.light));
    if (wb){
      html += sec('穿戴',
        card('心率', wb.hr + ' bpm') + card('血氧', wb.spo2 + ' %') +
        card('体温', wb.body_temp + ' ℃') + card('水分', wb.hydration + ' %') +
        card('能量', wb.energy + ' %') + card('疲劳', wb.fatigue + ' %') +
        card('步数', wb.steps) + card('电量', wb.battery + ' %'));
    }
    var fog = ((st.fog_name || '') + (st.fog_level !== undefined ? '·' + st.fog_level + '档' : ''));
    html += sec('环境',
      card('温度', st.temp + ' ℃') + card('湿度', st.humidity + ' %') +
      card('体感', st.feels + ' ℃') + card('气压', st.pressure + ' hPa') +
      card('风', st.wind + ' m/s') + card('电场', st.efield + ' kV/m') +
      card('能见度 · ' + fog, st.visibility + ' m') + card('积雪', st.snow_depth + ' cm') +
      card('SO₂', st.so2 + ' ppm') + card('CO₂', st.co2 + ' ppm') +
      card('环境站电量', st.battery + ' %') + card('天气', st.visibility >= 5000 ? '晴好' : '受限'));
    var notes = [];
    if (st.waiting) notes.push(['#ffd23a', '⏳ 终点在野兽附近，正在安全点等待它离开…']);
    if (st.resting){
      var rsMap = {spo2:'血氧偏低',visibility:'能见度太低',wind:'风太大',slippery:'路太滑',night:'天黑了',thunder:'雷暴',rain:'暴雨',avalanche:'雪崩',flood:'山洪',fatigue:'疲劳',hr:'心率过高',heat:'高温',dehydration:'脱水',energy:'能量不足',quake:'地震'};
      var rs = rsMap[st.rest_reason] || '';
      notes.push(['#ffd23a', '⏸ 正在休息' + (rs ? '（' + rs + '）' : '')]);
    }
    if (st.descending) notes.push(['#ff8a3c', '⬇ 休息未缓解，正在改道下撤到低海拔…']);
    if (st.camping) notes.push(['#ffd23a', '⛺ 快天黑了，正在改道去扎营地…']);
    if (st.speed_reasons && st.speed_reasons.length) notes.push(['#ffd23a', '🐢 减速慢行：' + st.speed_reasons.join(' / ') + '（×' + st.speed + '）']);
    if (st.collapsed) notes.push(['#ff3b30', '✖ 已倒下：' + st.collapsed.cause + '（' + st.collapsed.detail + '）· 自动 SOS']);
    if (st.water_detour) notes.push(['#4aa8ff', '💧 严重缺水，自动绕道取水（补水后继续原路线）']);
    if (st.instruction && st.instruction.op === 'arrived') notes.push(['#8fe3a8', '🏁 已到达终点，原地休息/监测']);
    if (st.solar > 0) notes.push(['#9fb4d4', '☀ 太阳能充电中（强度 ' + st.solar + '）']);
    if (wb && wb.sos) notes.push(['#ff3b30', '🆘 自动 SOS 已触发']);
    if (notes.length){
      html += '<div class="env-sec">状态</div><div class="env-grid">' +
        notes.map(function(n){ return '<div class="env-card wide env-note" style="color:' + n[0] + '">' + n[1] + '</div>'; }).join('') +
        '</div>';
    }
    el.innerHTML = html;
  }

  function applyRoute(st){
    if (!lastT || !st || st.route_version === undefined) return;
    if (lastRouteVersion !== null && st.route_version === lastRouteVersion) return;
    if (!st.route || !st.route.length) return;
    lastT.route = st.route;
    lastT.route_stats = st.route_stats || lastT.route_stats;
    lastRouteVersion = st.route_version;
    drawRoute(lastT);
  }

  function fetchEnv(){
    fetch('/api/env/state').then(function(r){ return r.json(); }).then(function(st){
      placePerson(st); renderEnv(st); applyRoute(st);
    });
  }
  var walking = false, monitorTimer = null, monitorBusy = false, wasCamping = false;
  function updateWalkBtn(){
    var b = document.getElementById('walkBtn');
    if (!b) return;
    b.textContent = walking ? '⏸ 停止行走' : '▶ 开始行走';
  }
  function monitorTick(){
    if (monitorBusy || !lastT) return;
    monitorBusy = true;
    var url = walking ? '/api/env/move' : '/api/env/rest';
    var body = walking ? JSON.stringify({steps: 8}) : '{}';
    fetch(url, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: body })
      .then(function(r){ return r.json(); })
      .then(function(st){
        monitorBusy = false;
        if (!st || st.error) return;
        var campJustStarted = (!wasCamping) && !!st.camping;
        wasCamping = !!st.camping;
        placePerson(st); renderEnv(st); applyRoute(st);
        var sosStop = !!(st.collapsed || st.manual_sos || (st.wearable && st.wearable.sos));
        if (walking && (sosStop || (st.pos >= st.total - 1 && !st.waiting && !st.resting && !st.camping && !st.water_detour))){
          walking = false; updateWalkBtn();
        }
        if (!walking && !st.collapsed && !sosStop && (st.emergency || (campJustStarted && st.pos < st.total - 1))){
          walking = true; updateWalkBtn();
          if (!fpMode && !view2d) setFP(true);
        }
      })
      .catch(function(){ monitorBusy = false; });
  }
  function setWalking(on){
    if (on && lastST && (lastST.collapsed || lastST.manual_sos || (lastST.wearable && lastST.wearable.sos))){
      walking = false; updateWalkBtn(); return;
    }
    walking = !!on;
    if (walking && !fpMode && !view2d) setFP(true);
    updateWalkBtn();
    monitorTick();
  }


// Log output: CSV downloads for event log and full sample history; printable event/sample view.
(function(){
  function exportHistory(kind){
    window.location.href = '/api/history/export?kind=' + encodeURIComponent(kind);
  }
  function printLogs(){
    var w = window.open('/api/history/print', '_blank', 'width=980,height=820');
    if (!w) alert('浏览器阻止了打印窗口，请允许弹窗后重试。');
  }
  var ev = document.getElementById('btnExportEvents');
  if (ev) ev.onclick = function(){ exportHistory('events'); };
  var sm = document.getElementById('btnExportSamples');
  if (sm) sm.onclick = function(){ exportHistory('samples'); };
  var pr = document.getElementById('btnPrintLogs');
  if (pr) pr.onclick = printLogs;
})();
