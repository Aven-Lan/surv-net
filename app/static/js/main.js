/* SURV-NET front-end: generate/init, DOM bindings and render loop. */
  window.addEventListener('error', function(e){ showError('JS 错误：' + e.message); });

  var reqId = 0;
  function generate(presetId){
    walking = false; updateWalkBtn();
    var my = ++reqId;
    loading.style.display = 'flex'; errBox.style.display = 'none';
    var url = '/api/generate';
    var qs = [];
    if (presetId) qs.push('preset=' + presetId);
    var s = document.getElementById('seed').value.trim();
    if (s !== '' && !isNaN(Number(s))) qs.push('seed=' + encodeURIComponent(s));
    if (qs.length) url += '?' + qs.join('&');
    fetch(url).then(function(r){
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function(T){
      if (my !== reqId) return;
      if (T.error) throw new Error(T.error);
      instrCritKey = null;
      disp = null; dispTarget = null; followAng = null; followLook = null; followSnap = true;
      build(T);
      loading.style.display = 'none';
    }).catch(function(e){
      if (my !== reqId) return;
      loading.style.display = 'none';
      showError('生成失败：' + e.message);
    });
  }

  function initWorld(){
    var load = document.getElementById('loading');
    load.style.display = 'flex';
    fetch('/api/current').then(function(r){
      if (!r.ok) throw new Error('no current world');
      return r.json();
    }).then(function(T){
      if (T.error) throw new Error(T.error);
      disp = null; dispTarget = null; followAng = null; followLook = null; followSnap = true;
      instrCritKey = null;
      build(T);
      load.style.display = 'none';
      monitorTick();
    }).catch(function(){
      load.style.display = 'none';
      generate(null);
    });
  }

  fetch('/static/avatar/ran_survive_actions.json').then(function(r){ return r.json(); }).then(function(cfg){ avatarActions = cfg; }).catch(function(){});
  fetch('/api/presets').then(function(r){ return r.json(); }).then(function(list){
    var sel = document.getElementById('sel');
    list.forEach(function(p){
      var o = document.createElement('option');
      o.value = p.id;
      o.textContent = '#' + p.id + ' ' + p.name + '  (' + p.climate + ')';
      sel.appendChild(o);
    });
  });


  document.querySelectorAll('.appbtn[data-panel]').forEach(function(btn){
    btn.onclick = function(){
      var panel = document.getElementById('p-' + btn.getAttribute('data-panel'));
      var was = panel && panel.classList.contains('show');
      document.querySelectorAll('.panel').forEach(function(x){ x.classList.remove('show'); });
      document.querySelectorAll('.appbtn').forEach(function(x){ x.classList.remove('on'); });
      if (panel && !was){ panel.classList.add('show'); btn.classList.add('on'); }
    };
  });
  document.getElementById('btnInstrOpen').onclick = function(){ if (instrCur) openInstr(instrCur, false); };
  var chartBtn = document.querySelector('.appbtn[data-panel="charts"]');
  if (chartBtn) chartBtn.addEventListener('click', function(){ setTimeout(loadHistory, 50); });
  document.getElementById('soundBtn').onclick = function(){ setSound(!soundOn); };
  document.getElementById('btnMove').onclick = moveEnv;
  document.getElementById('roleSpeak').onclick = speakAvatarLine;
  document.getElementById('roleSilent').onclick = silenceAvatar;
  document.getElementById('btnFP').onclick = function(){
    if (view2d){ view2d = false; document.getElementById('view2d').classList.remove('show'); document.getElementById('btn2D').classList.remove('on'); }
    setFP(!fpMode);
  };
  document.getElementById('btn2D').onclick = function(){
    view2d = !view2d;
    document.getElementById('view2d').classList.toggle('show', view2d);
    document.getElementById('btn2D').classList.toggle('on', view2d);
    if (view2d){ setFP(false); }
  };
  document.getElementById('btn2dClose').onclick = function(){
    view2d = false;
    document.getElementById('view2d').classList.remove('show');
    document.getElementById('btn2D').classList.remove('on');
  };
  document.getElementById('imPrev').onclick = function(){ instrPage = Math.max(0, instrPage - 1); renderInstrPage(); };
  document.getElementById('imNext').onclick = function(){ instrPage = Math.min((instrCur && instrCur.pages ? instrCur.pages.length : 1) - 1, instrPage + 1); renderInstrPage(); };
  document.getElementById('imYes').onclick = function(){ closeInstr(); };
  document.getElementById('imClose').onclick = function(){ closeInstr(); };
  document.getElementById('btnTbReport').onclick = function(){ tbRpc('env-01', 'request_report', {}); };
  document.getElementById('btnSosClear').onclick = function(){
    fetch('/api/sos/clear', { method: 'POST' }).then(function(r){ return r.json(); }).then(function(){
      var el = document.getElementById('tbstate');
      if (el) el.textContent = 'SOS 已解除';
      if (typeof monitorTick === 'function') monitorTick();
    }).catch(function(){
      var el = document.getElementById('tbstate');
      if (el) el.textContent = '解除 SOS 失败';
    });
  };
  document.getElementById('btnTbSos').onclick = function(){
    // Safety fallback: local SOS works even when MQTT/ThingsBoard is unavailable;
    // the wearable RPC still runs as the cloud-loop demonstration.
    fetch('/api/sos', { method: 'POST' }).catch(function(){});
    tbRpc('wearable-01', 'sos', {});
  };
  document.getElementById('btnTbRead').onclick = tbRead;
  document.getElementById('walkBtn').onclick = function(){ setWalking(!walking); };
  document.getElementById('btnReset').onclick = function(){
    walking = false; updateWalkBtn();
    fetch('/api/env/reset', { method: 'POST' })
      .then(function(r){ return r.json(); })
      .then(function(st){
        disp = null; dispTarget = null; followAng = null; followLook = null; followSnap = true;
        placePerson(st); renderEnv(st); applyRoute(st);
      });
  };

  document.getElementById('routemode').onchange = function(e){
    fetch('/api/route/select', { method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({mode: e.target.value}) })
      .then(function(r){ return r.json(); })
      .then(function(res){
        if (res.error){ showError(res.error); return; }
        if (lastT){
          lastT.route = res.route;
          lastT.route_stats = res.stats;
          lastT.route_label = res.label;
          if (res.route_version !== undefined) lastT.route_version = res.route_version;
          drawRoute(lastT);
        }
      });
  };

  document.getElementById('chInfra').onchange = function(e){
    infraOn = e.target.checked;
    if (lastT) build(lastT);
    updatePreview();
    var b2 = document.getElementById('v2d-bg'); if (b2) b2.setAttribute('href', '/static/preview.png?t=' + Date.now());
  };

  document.getElementById('chHydro').onchange = function(e){
    hydroOn = e.target.checked;
    if (lastT) build(lastT);
    updatePreview();
    var b2 = document.getElementById('v2d-bg'); if (b2) b2.setAttribute('href', '/static/preview.png?t=' + Date.now());
  };

  document.getElementById('chHaz').onchange = function(e){
    hazardOn = e.target.checked;
    if (lastT) build(lastT);
    updatePreview();
    var b2 = document.getElementById('v2d-bg'); if (b2) b2.setAttribute('href', '/static/preview.png?t=' + Date.now());
  };

  document.getElementById('cmode').onchange = function(e){
    colorMode = e.target.value;
    if (lastT) build(lastT);
  };

  document.getElementById('btnGo').onclick = function(){
    generate(document.getElementById('sel').value);
  };
  document.getElementById('btnRand').onclick = function(){
    document.getElementById('seed').value = '';
    generate(null);
  };

  window.addEventListener('resize', function(){
    if (!camera) return;
    camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix();
    renderer.setSize(innerWidth, innerHeight);
  });

  init();
  setSky(8);
  var _lastFrame = performance.now();
  (function loop(){
    requestAnimationFrame(loop);
    var now = performance.now();
    var dt = Math.min(0.06, (now - _lastFrame) / 1000);
    _lastFrame = now;
    if (dispTarget && lastT){
      var MM = lastT.meta, NN = MM.size, HH = lastT.height, MINH = MM.elev_min, CELLL = MM.cell_m, VEXV = 1.6;
      var tdx = dispTarget.x - disp.x, tdy = dispTarget.y - disp.y;
      var td = Math.hypot(tdx, tdy);
      if (td > 80){ disp.x = dispTarget.x; disp.y = dispTarget.y; }
      else if (td > 0.03){
        var spd = Math.min(td, Math.min(9.0, td / 1.8) * dt);
        disp.x += tdx / td * spd;
        disp.y += tdy / td * spd;
      }
      var hh0 = heightAtY(lastT, disp.x, disp.y);
      if (personMesh) personMesh.position.set(disp.x - NN/2, hh0 + 1.2, disp.y - NN/2);
      updateAvatar(dt, now / 1000, lastST);
      updateTent(lastST, now / 1000);
      if (routeGroup) routeGroup.visible = !(tentRoot && tentRoot.visible) && avatarSit < 0.5;
      if (goalMesh) goalMesh.visible = avatarLie < 0.15 && !(now / 1000 < avatarGreetUntil) && !(tentRoot && tentRoot.visible) && avatarSit < 0.15;
      if (view2d){
        var me2 = document.getElementById('v2d-me');
        if (me2){ me2.setAttribute('cx', disp.x); me2.setAttribute('cy', disp.y); }
      }
    }
    if (fpMode && !view2d && lastT && lastST){
      var M = lastT.meta, N = M.size;
      var rr = lastT.route || [];
      var pi = Math.min(lastST.pos || 0, rr.length - 1);
      var cur = disp ? [disp.x, disp.y] : (rr[pi] || [lastST.x, lastST.y]);
      var nxt = rr[Math.min(pi + 1, rr.length - 1)] || cur;
      var rdx = nxt[0] - cur[0], rdz = nxt[1] - cur[1];
      var rl = Math.hypot(rdx, rdz);
      var targA = (rl > 1e-6) ? Math.atan2(rdx / rl, rdz / rl) : (followAng === null ? 0 : followAng);
      if (followAng === null) followAng = targA;
      var da = Math.atan2(Math.sin(targA - followAng), Math.cos(targA - followAng));
      var stepA = da * Math.min(1, dt * 0.3);
      var capA = 0.35 * dt;
      if (stepA > capA) stepA = capA; else if (stepA < -capA) stepA = -capA;
      followAng += stepA;
      var fdx = Math.sin(followAng), fdz = Math.cos(followAng);
      var y1 = heightAtY(lastT, cur[0], cur[1]);
      var bx = cur[0] - N/2 - fdx * 10.5, bz = cur[1] - N/2 - fdz * 10.5;
      var cy = Math.max(y1, heightAtY(lastT, bx + N/2, bz + N/2)) + 5.3;
      var targetPos = new THREE.Vector3(bx, cy, bz);
      var lookPoint = new THREE.Vector3(cur[0] - N/2 + fdx * 4.5, y1 + 2.7, cur[1] - N/2 + fdz * 4.5);
      if (followSnap || !followLook){
        camera.position.copy(targetPos);
        followLook = lookPoint.clone();
        followSnap = false;
      } else {
        camera.position.lerp(targetPos, Math.min(1, dt * 3.0));
        followLook.lerp(lookPoint, Math.min(1, dt * 2.5));
      }
      camera.lookAt(followLook);
    } else {
      controls.update();
    }
    stepPrecip(rainPoints, dt, 3.0);
    stepPrecip(snowPoints, dt, 2.0);
    stepPrecip(dustPoints, dt, 10.0);
    if (routeFlowMat && routeFlowMat.map) routeFlowMat.map.offset.x -= dt * 0.32;
    renderer.render(scene, camera);
  })();

  // 首次进来先随机生成一个
  initWorld();
  monitorTimer = setInterval(monitorTick, 1800);
  setInterval(loadHistory, 3500);
  setInterval(refreshUploadStatus, 2000);
  refreshUploadStatus();
