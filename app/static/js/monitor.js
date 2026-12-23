/* SURV-NET front-end: monitoring actions, weather, infrastructure layers, cloud status. */
  function moveEnv(){
    fetch('/api/env/move', { method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({steps: 8}) })
      .then(function(r){ return r.json(); })
      .then(function(st){ placePerson(st); renderEnv(st); applyRoute(st); });
  }

  function buildInfra(T){
    if (infraGroup){
      scene.remove(infraGroup);
      infraGroup.traverse(function(o){ if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
      infraGroup = null;
    }
    if (!infraOn || !lastT) return;
    var M = T.meta, N = M.size, Hh = T.height, MIN_H = M.elev_min, CELL = M.cell_m, VEX = 1.6;
    infraGroup = new THREE.Group();
    var toY = function(i){ return (Hh[i] - MIN_H) / CELL * VEX + 2; };
    (T.roads || []).forEach(function(r){
      var pts = r.path.map(function(p){
        var i = p[1] * N + p[0];
        return new THREE.Vector3(p[0] - N/2, toY(i) + 1.2, p[1] - N/2);
      });
      if (pts.length > 1){
        var line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),
                    new THREE.LineBasicMaterial({ color: 0xf2f2f2 }));
        infraGroup.add(line);
      }
    });
    var sg = new THREE.BoxGeometry(4, 4, 4);
    (T.settlements || []).forEach(function(st){
      var i = st.y * N + st.x;
      var m = new THREE.Mesh(sg, new THREE.MeshBasicMaterial({ color: 0xfff060 }));
      m.position.set(st.x - N/2, toY(i) + 4, st.y - N/2);
      infraGroup.add(m);
    });
    function dots(list, color, size){
      if (!list) return;
      var g = new THREE.SphereGeometry(size, 10, 8);
      var mat = new THREE.MeshBasicMaterial({ color: color });
      list.forEach(function(p){
        var i = p.y * N + p.x;
        var m = new THREE.Mesh(g, mat);
        m.position.set(p.x - N/2, toY(i) + 4, p.y - N/2);
        infraGroup.add(m);
      });
    }
    dots(T.food_points, 0x56d364, 3);
    dots(T.shelter_points, 0xc79a6b, 3);
    dots(T.water_points, 0x4aa8ff, 3);
    scene.add(infraGroup);
  }

  function buildHazard(T){
    if (hazardGroup){
      scene.remove(hazardGroup);
      hazardGroup.traverse(function(o){ if (o.geometry) o.geometry.dispose(); });
      hazardGroup = null;
    }
    if (!hazardOn || !T.hazard_points) return;
    var M = T.meta, Hh = T.height, MIN_H = M.elev_min, CELL = M.cell_m, VEX = 1.6, N = M.size;
    hazardGroup = new THREE.Group();
    var geom = new THREE.SphereGeometry(1.8, 12, 10);
    var mat = new THREE.MeshBasicMaterial({ color: 0xff3b30 });
    for (var i = 0; i < T.hazard_points.length; i++){
      var p = T.hazard_points[i], idx = p.y * N + p.x;
      var m = new THREE.Mesh(geom, mat);
      m.position.set(p.x - N/2, (Hh[idx] - MIN_H) / CELL * VEX + 5, p.y - N/2);
      hazardGroup.add(m);
    }
    scene.add(hazardGroup);
  }

  function buildBlock(T){
    var M = T.meta, N = M.size, Hh = T.height, MIN_H = M.elev_min, CELL = M.cell_m, VEX = 1.6;
    if (blockGroup){
      scene.remove(blockGroup);
      blockGroup.traverse(function(o){ if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
      blockGroup = null;
    }
    var depthM = 800, baseY = -depthM / CELL * VEX, K = 16;
    var strata = [[176,138,104],[150,110,80],[120,84,66],[104,90,78],[138,110,90],[92,70,58]];
    var bandM = 100;
    var pos = [], col = [], idx = [];
    function addWall(pts){
      var start = pos.length / 3;
      for (var i = 0; i < pts.length; i++){
        var p = pts[i], top = (p[2] - MIN_H) / CELL * VEX;
        for (var k = 0; k <= K; k++){
          var t = k / K, y = baseY + (top - baseY) * t;
          pos.push(p[0], y, p[1]);
          var hm = MIN_H + y * CELL / VEX;
          var ci = ((Math.floor(hm / bandM) % strata.length) + strata.length) % strata.length;
          col.push(srgb2lin(strata[ci][0]), srgb2lin(strata[ci][1]), srgb2lin(strata[ci][2]));
        }
      }
      for (var i2 = 0; i2 < pts.length - 1; i2++){
        for (var k2 = 0; k2 < K; k2++){
          var a = start + i2 * (K + 1) + k2, b = start + (i2 + 1) * (K + 1) + k2;
          idx.push(a, b, a + 1, b, b + 1, a + 1);
        }
      }
    }
    var north = [], south = [], west = [], east = [];
    for (var ix = 0; ix < N; ix++){
      north.push([ix - N/2, -N/2, Hh[ix]]);
      south.push([ix - N/2, (N-1) - N/2, Hh[(N-1)*N + ix]]);
    }
    for (var iy = 0; iy < N; iy++){
      west.push([-N/2, iy - N/2, Hh[iy*N]]);
      east.push([(N-1) - N/2, iy - N/2, Hh[iy*N + (N-1)]]);
    }
    addWall(north); addWall(south); addWall(west); addWall(east);
    var geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pos), 3));
    geo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(col), 3));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    var mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1.0, metalness: 0, side: THREE.DoubleSide });
    var walls = new THREE.Mesh(geo, mat);
    var bg = new THREE.PlaneGeometry(N, N); bg.rotateX(Math.PI / 2);
    var bottom = new THREE.Mesh(bg, new THREE.MeshStandardMaterial({ color: 0x2a1e16, roughness: 1.0, side: THREE.DoubleSide }));
    bottom.position.y = baseY;
    blockGroup = new THREE.Group();
    blockGroup.add(walls); blockGroup.add(bottom);
    scene.add(blockGroup);
  }

  function updateLegend(){
    var el = document.getElementById('legend');
    if (!lastT){ el.innerHTML = ''; return; }
    var M = lastT.meta, emin = M.elev_min, emax = M.elev_max, n = ELEV_BANDS.length;
    var html = '';
    if (colorMode === 'elev'){
      for (var i = n - 1; i >= 0; i--){
        var a = Math.round(emin + (emax - emin) * i / n), b = Math.round(emin + (emax - emin) * (i + 1) / n);
        var c = ELEV_BANDS[i];
        html += '<div class="row"><span class="sw" style="background:rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')"></span>' + a + '–' + b + ' m</div>';
      }
    } else {
      for (var k = 0; k < lastT.biome_names.length; k++){
        var cc = lastT.biome_colors[k];
        html += '<div class="row"><span class="sw" style="background:rgb(' + cc[0] + ',' + cc[1] + ',' + cc[2] + ')"></span>' + lastT.biome_names[k] + '</div>';
      }
    }
    el.innerHTML = html;
  }

  var loading = document.getElementById('loading'), errBox = document.getElementById('err');
  function showError(msg){ errBox.style.display = 'block'; errBox.textContent = msg; }
  function _mix(a, b, t){
    return [a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t, a[2]+(b[2]-a[2])*t];
  }
  function setSky(hour, st){
    if (!skyCtx || !skyTex) return;
    var h = (hour === undefined) ? 12 : hour;
    var f = 0;
    if (h > 6 && h < 18) f = Math.max(0, Math.sin(Math.PI * (h - 6) / 12));
    var top = _mix([8, 16, 40], [46, 110, 190], f);
    var bot = _mix([16, 26, 52], [184, 220, 255], f);
    var haze = 0;
    if (st && st.visibility !== undefined) haze = Math.max(0, Math.min(1, 1 - st.visibility / 2500));
    if (haze > 0.02 && st && st.haze){
      var hc = st.haze === 'dust' ? [190, 160, 105] : (st.haze === 'fog' ? [188, 198, 210] : [222, 232, 240]);
      top = _mix(top, hc, haze * 0.85);
      bot = _mix(bot, hc, haze * 0.9);
    }
    var g = skyCtx.createLinearGradient(0, 0, 0, 256);
    g.addColorStop(0, 'rgb(' + (top[0]|0) + ',' + (top[1]|0) + ',' + (top[2]|0) + ')');
    g.addColorStop(1, 'rgb(' + (bot[0]|0) + ',' + (bot[1]|0) + ',' + (bot[2]|0) + ')');
    skyCtx.fillStyle = g; skyCtx.fillRect(0, 0, 2, 256);
    skyTex.needsUpdate = true;
    if (scene && scene.fog){
      scene.fog.color.setRGB(bot[0]/255, bot[1]/255, bot[2]/255);
      scene.fog.near = 520 - 420 * haze;
      scene.fog.far = 1200 - 760 * haze;
    }
  }

  function makePrecip(count, color, opacity, vmin, vmax){
    var g = new THREE.BufferGeometry();
    var pos = new Float32Array(count * 3), vel = new Float32Array(count);
    for (var i = 0; i < count; i++){
      pos[i*3] = (Math.random()*2-1) * PRECIP_XZ;
      pos[i*3+1] = Math.random() * PRECIP_H;
      pos[i*3+2] = (Math.random()*2-1) * PRECIP_XZ;
      vel[i] = vmin + Math.random() * (vmax - vmin);
    }
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setDrawRange(0, 0);
    var m = new THREE.PointsMaterial({ color: color, size: 2, transparent: true, opacity: opacity,
        depthWrite: false, sizeAttenuation: true });
    var p = new THREE.Points(g, m);
    p.frustumCulled = false;
    p.visible = false;
    scene.add(p);
    return { p: p, vel: vel };
  }
  function setPrecip(st){
    if (!st) return;
    windNow = st.wind || 0;
    if (rainPoints){
      var ri = Math.min(1, (st.rain_rate || 0) / 30);
      rainPoints.p.visible = ri > 0.02;
      rainPoints.p.geometry.setDrawRange(0, Math.floor(RAIN_N * ri));
      rainPoints.p.material.size = 1.0 + 2.4 * ri;
      rainPoints.p.material.opacity = 0.35 + 0.4 * ri;
    }
    if (snowPoints){
      var si = Math.min(1, (st.snowfall || 0) / 20);
      snowPoints.p.visible = si > 0.02;
      snowPoints.p.geometry.setDrawRange(0, Math.floor(SNOW_N * si));
      snowPoints.p.material.size = 1.6 + 3.0 * si;
      snowPoints.p.material.opacity = 0.6 + 0.35 * si;
    }
    if (dustPoints){
      var di = (st.haze === 'dust') ? Math.max(0.15, Math.min(1, (1200 - (st.visibility || 0)) / 900)) : 0;
      dustPoints.p.visible = di > 0.02;
      dustPoints.p.geometry.setDrawRange(0, Math.floor(3000 * di));
      dustPoints.p.material.size = 2.0 + 2.0 * di;
    }
  }
  function stepPrecip(obj, dt, drift){
    if (!obj || !obj.p.visible) return;
    var n = obj.p.geometry.drawRange.count;
    if (n <= 0) return;
    var arr = obj.p.geometry.attributes.position.array, vel = obj.vel;
    for (var i = 0; i < n; i++){
      var k = i * 3;
      arr[k+1] -= vel[i] * dt;
      arr[k] += windNow * drift * dt;
      if (arr[k+1] < 0){
        arr[k+1] += PRECIP_H;
        arr[k] = (Math.random()*2-1) * PRECIP_XZ;
        arr[k+2] = (Math.random()*2-1) * PRECIP_XZ;
      }
      if (arr[k] > PRECIP_XZ) arr[k] -= PRECIP_XZ * 2;
    }
    obj.p.geometry.attributes.position.needsUpdate = true;
  }

  function tbRpc(device, method, params){
    var el = document.getElementById('tbstate');
    el.textContent = 'RPC ' + device + ' ' + method + ' …';
    fetch('/api/tb/rpc', { method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({device: device, method: method, params: params || {}}) })
      .then(function(r){ return r.json(); })
      .then(function(res){
        el.textContent = 'RPC ' + device + ' ' + method + ' → ' +
          (res.ok ? JSON.stringify(res.response) : (res.error || '失败'));
      })
      .catch(function(){ el.textContent = 'RPC 失败'; });
  }
  function tbRead(){
    var el = document.getElementById('tbstate');
    fetch('/api/tb/telemetry?device=env-01&keys=temp,rain_rate,visibility,report_rate,calibrated,offline_backfill,offline_backfill_samples,offline_backfill_from,offline_backfill_to')
      .then(function(r){ return r.json(); })
      .then(function(res){
        el.textContent = res.ok ? '云端 env-01：' + JSON.stringify(res.telemetry) : (res.error || '失败');
      })
      .catch(function(){ el.textContent = '读取失败'; });
  }


  function agoText(sec){
    if (sec === null || sec === undefined) return '—';
    if (sec < 2) return '刚刚';
    if (sec < 60) return Math.round(sec) + ' 秒前';
    if (sec < 3600) return Math.round(sec / 60) + ' 分钟前';
    return Math.round(sec / 3600) + ' 小时前';
  }
  function setUploadUI(d){
    var dot = document.getElementById('uploadStateDot');
    var title = document.getElementById('uploadTitle');
    var sub = document.getElementById('uploadSub');
    var dev = document.getElementById('uploadDev');
    var mini = document.getElementById('uploadMini');
    var badge = document.getElementById('cloudBadge');
    if (!dot || !title || !sub || !dev) return;
    if (!d || !d.ok){
      if (dot) dot.style.background = '#51627e';
      title.textContent = '上传状态暂不可用';
      sub.textContent = '稍后自动重试';
      dev.innerHTML = '';
      if (mini) mini.textContent = '☁ 本地记录上传状态：暂不可用';
      if (badge) badge.style.background = '#51627e';
      return;
    }
    var pending = d.pending_total || 0;
    var online = !!d.bridge_online;
    var color = pending > 0 ? '#ffd23a' : (online ? '#8fe3a8' : '#ff5a4a');
    var head = pending > 0 ? (online ? ('有 ' + pending + ' 条记录等待下一轮上报') : ('有 ' + pending + ' 条本地记录待补传')) : (online ? '本地记录已上传' : '上传已停止');
    var line;
    if (pending > 0) line = online ? 'bridge 在线，按周期上报；这些记录会在下一轮发送' : '本地继续记录；bridge 恢复后自动补齐';
    else if (online) line = '最后上报：' + agoText(d.last_upload_ago_s);
    else line = '等待 bridge 上报；本地记录仍在保存';
    if (d.last_backfill){
      line += ' · 最近补传 ' + d.last_backfill.samples + ' 条（行程 ' +
              d.last_backfill.from + '–' + d.last_backfill.to + ' 分钟';
      if (d.last_backfill.ago_s !== null && d.last_backfill.ago_s !== undefined) line += '，' + agoText(d.last_backfill.ago_s);
      line += '）';
    }
    if (d.transport === 'rest') line += ' · 当前通道：REST 回退（MQTT 暂不可用）';
    else if (d.transport === 'mqtt') line += ' · 当前通道：MQTT';
    dot.style.background = color;
    title.textContent = head;
    sub.textContent = line;
    if (mini){
      mini.textContent = '☁ 本地记录：' + (pending > 0 ? ('待补传 ' + pending + ' 条') : (online ? '已上传' : '未上传')) +
        (d.last_backfill ? (' · 最近补传 ' + d.last_backfill.samples + ' 条') : '');
      mini.style.color = color;
    }
    if (badge) { badge.style.background = color; badge.title = head; }
    var names = ['env-01', 'wearable-01', 'uav-01'];
    dev.innerHTML = names.map(function(name){
      var info = (d.devices && d.devices[name]) || {};
      var p = info.pending || 0;
      var label = name.replace('-01', '');
      return '<span class="ub-chip ' + (p > 0 ? 'pending' : 'ok') + '">' + label + (p > 0 ? (' 待补 ' + p) : ' ✓') + '</span>';
    }).join('');
  }
  function refreshUploadStatus(){
    fetch('/api/offline/status').then(function(r){ return r.json(); }).then(function(d){
      setUploadUI(d);
    }).catch(function(){ setUploadUI(null); });
  }

  function updatePreview(){
    var src = '/static/preview.png';
    if (infraOn) src = '/static/preview_infra.png';
    else if (hydroOn) src = '/static/preview_hydro.png';
    else if (hazardOn) src = '/static/preview_hazard.png';
    document.getElementById('pv').src = src + '?t=' + Date.now();
  }
